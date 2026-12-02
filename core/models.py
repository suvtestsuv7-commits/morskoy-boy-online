"""Базовые модели и константы для Морского боя."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any

BOARD_SIZE = 10
FLEET_SIZES: tuple[int, ...] = (4, 3, 3, 2, 2, 2, 1, 1, 1, 1)
COL_LABELS: tuple[str, ...] = ("А", "Б", "В", "Г", "Д", "Е", "Ж", "З", "И", "К")

Coord = tuple[int, int]


class CellState(str, Enum):
    """Состояние клетки игрового поля."""

    EMPTY = "empty"
    SHIP = "ship"
    MISS = "miss"
    HIT = "hit"
    SUNK = "sunk"


class Orientation(str, Enum):
    """Ориентация корабля на поле."""

    HORIZONTAL = "H"
    VERTICAL = "V"

    def toggled(self) -> Orientation:
        """Возвращает противоположную ориентацию."""
        return (
            Orientation.VERTICAL
            if self is Orientation.HORIZONTAL
            else Orientation.HORIZONTAL
        )


class ShotOutcome(str, Enum):
    """Результат выстрела по клетке."""

    MISS = "miss"
    HIT = "hit"
    SUNK = "sunk"
    WIN = "win"


@dataclass
class Ship:
    """Модель корабля на доске."""

    row: int
    col: int
    length: int
    orientation: Orientation
    hits: set[Coord] = field(default_factory=set)

    @property
    def cells(self) -> list[Coord]:
        """Возвращает список координат всех палуб корабля."""
        if self.orientation is Orientation.HORIZONTAL:
            return [(self.row, self.col + offset) for offset in range(self.length)]
        return [(self.row + offset, self.col) for offset in range(self.length)]

    @property
    def is_sunk(self) -> bool:
        """Проверяет, потоплен ли корабль полностью."""
        return len(self.hits) >= self.length

    def surrounding_cells(self, board_size: int = BOARD_SIZE) -> list[Coord]:
        """Возвращает все клетки в буферной зоне 1 клетки вокруг корабля."""
        ship_cells = set(self.cells)
        neighbors: set[Coord] = set()
        for r, c in ship_cells:
            for dr in (-1, 0, 1):
                for dc in (-1, 0, 1):
                    nr, nc = r + dr, c + dc
                    if 0 <= nr < board_size and 0 <= nc < board_size:
                        if (nr, nc) not in ship_cells:
                            neighbors.add((nr, nc))
        return sorted(neighbors)

    def to_dict(self) -> dict[str, Any]:
        """Сериализует описание корабля в словарь (без секретных полей)."""
        return {
            "row": self.row,
            "col": self.col,
            "length": self.length,
            "orientation": self.orientation.value,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Ship:
        """Создаёт корабль из словаря."""
        if not isinstance(data, dict):
            raise ValueError("Описание корабля должно быть словарём")
        for key in ("row", "col", "length", "orientation"):
            if key not in data:
                raise ValueError(f"Отсутствует обязательное поле корабля: {key}")

        row = data["row"]
        col = data["col"]
        length = data["length"]
        for name, val in (("row", row), ("col", col), ("length", length)):
            if isinstance(val, bool) or not isinstance(val, int):
                raise ValueError(f"Поле {name} должно быть целым числом")

        return cls(
            row=row,
            col=col,
            length=length,
            orientation=Orientation(data["orientation"]),
        )


@dataclass(frozen=True)
class ShotResult:
    """Подробный результат выстрела."""

    outcome: ShotOutcome
    coord: Coord
    sunk_ship: Ship | None = None
    auto_misses: tuple[Coord, ...] = ()

    @property
    def keeps_turn(self) -> bool:
        """При попадании или потоплении ход остаётся за стрелявшим."""
        return self.outcome in (ShotOutcome.HIT, ShotOutcome.SUNK)


def format_coord(coord: Coord) -> str:
    """Преобразует (row, col) в читаемый вид вроде 'А1' или 'К10'."""
    row, col = coord
    if not (0 <= row < BOARD_SIZE and 0 <= col < BOARD_SIZE):
        raise ValueError(f"Координата вне поля: {coord}")
    return f"{COL_LABELS[col]}{row + 1}"


def parse_coord(text: str) -> Coord:
    """Преобразует строку вроде 'А1' в (row, col)."""
    cleaned = text.strip().upper()
    if len(cleaned) < 2:
        raise ValueError(f"Некорректная координата: {text!r}")
    col_char, row_str = cleaned[0], cleaned[1:]
    if col_char not in COL_LABELS:
        raise ValueError(f"Неизвестная колонка {col_char!r} в координате {text!r}")
    if not row_str.isdigit():
        raise ValueError(f"Некорректный номер строки в координате {text!r}")
    row = int(row_str) - 1
    col = COL_LABELS.index(col_char)
    if not (0 <= row < BOARD_SIZE):
        raise ValueError(f"Номер строки вне диапазона 1..{BOARD_SIZE}: {text!r}")
    return row, col
