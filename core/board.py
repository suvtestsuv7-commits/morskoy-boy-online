"""Игровая доска Морского боя: расстановка, валидация, выстрелы."""

from __future__ import annotations

import random
from collections import Counter
from typing import Any

from .models import (
    BOARD_SIZE,
    FLEET_SIZES,
    CellState,
    Coord,
    Orientation,
    Ship,
    ShotOutcome,
    ShotResult,
)


class Board:
    """Представляет поле 10×10 одного игрока."""

    def __init__(self, size: int = BOARD_SIZE) -> None:
        self.size = size
        self.grid: list[list[CellState]] = [
            [CellState.EMPTY for _ in range(size)] for _ in range(size)
        ]
        self.ships: list[Ship] = []
        self._cell_to_ship: dict[Coord, Ship] = {}

    def clear(self) -> None:
        """Очищает доску и удаляет все корабли."""
        self.grid = [
            [CellState.EMPTY for _ in range(self.size)] for _ in range(self.size)
        ]
        self.ships.clear()
        self._cell_to_ship.clear()

    def in_bounds(self, row: int, col: int) -> bool:
        """Проверяет, находится ли клетка внутри поля."""
        return 0 <= row < self.size and 0 <= col < self.size

    def can_place_ship(
        self,
        row: int,
        col: int,
        length: int,
        orientation: Orientation,
    ) -> bool:
        """Проверяет, можно ли поставить корабль по правилам (без касания углами)."""
        if length < 1 or length > 4:
            return False
        candidate = Ship(row=row, col=col, length=length, orientation=orientation)
        for r, c in candidate.cells:
            if not self.in_bounds(r, c):
                return False
            for dr in (-1, 0, 1):
                for dc in (-1, 0, 1):
                    nr, nc = r + dr, c + dc
                    if self.in_bounds(nr, nc) and (nr, nc) in self._cell_to_ship:
                        return False
        return True

    def place_ship(
        self,
        row: int,
        col: int,
        length: int,
        orientation: Orientation,
    ) -> Ship:
        """Размещает корабль на поле или выбрасывает ValueError."""
        if not self.can_place_ship(row, col, length, orientation):
            raise ValueError(
                f"Невозможно разместить корабль длиной {length} в ({row}, {col}) ({orientation.value})"
            )
        ship = Ship(row=row, col=col, length=length, orientation=orientation)
        self.ships.append(ship)
        for r, c in ship.cells:
            self.grid[r][c] = CellState.SHIP
            self._cell_to_ship[(r, c)] = ship
        return ship

    def ship_at(self, row: int, col: int) -> Ship | None:
        """Возвращает корабль, занимающий клетку (row, col), либо None."""
        return self._cell_to_ship.get((row, col))

    def remove_ship_at(self, row: int, col: int) -> Ship | None:
        """Удаляет корабль, занимающий клетку (row, col), и возвращает его."""
        ship = self._cell_to_ship.get((row, col))
        if ship is None:
            return None
        self.ships.remove(ship)
        for r, c in ship.cells:
            del self._cell_to_ship[(r, c)]
            self.grid[r][c] = CellState.EMPTY
        return ship

    def is_fleet_complete(self) -> bool:
        """Проверяет, выставлен ли ровно классический флот из 10 кораблей."""
        placed_sizes = sorted((s.length for s in self.ships), reverse=True)
        return tuple(placed_sizes) == FLEET_SIZES

    def missing_ship_sizes(self) -> list[int]:
        """Возвращает список длин ещё не расставленных кораблей."""
        required = Counter(FLEET_SIZES)
        current = Counter(s.length for s in self.ships)
        missing: list[int] = []
        for length in sorted(required.keys(), reverse=True):
            diff = max(0, required[length] - current[length])
            missing.extend([length] * diff)
        return missing

    def place_fleet_randomly(self, rng: random.Random | None = None) -> None:
        """Случайным образом расставляет полный флот из 10 кораблей."""
        generator = rng or random.Random()
        for _ in range(200):
            self.clear()
            placed_all = True
            for length in FLEET_SIZES:
                candidates: list[tuple[int, int, Orientation]] = []
                for orientation in (Orientation.HORIZONTAL, Orientation.VERTICAL):
                    for r in range(self.size):
                        for c in range(self.size):
                            if self.can_place_ship(r, c, length, orientation):
                                candidates.append((r, c, orientation))
                if not candidates:
                    placed_all = False
                    break
                r, c, orientation = generator.choice(candidates)
                self.place_ship(r, c, length, orientation)
            if placed_all and self.is_fleet_complete():
                return
        raise RuntimeError("Не удалось сгенерировать случайную расстановку флота")

    def export_ships(self) -> list[dict[str, Any]]:
        """Экспортирует расстановку кораблей для отправки на сервер."""
        return [ship.to_dict() for ship in self.ships]

    @classmethod
    def from_ships_data(cls, ships_data: list[dict[str, Any]]) -> Board:
        """Создаёт доску из списка кораблей и строго проверяет соответствие правилам."""
        if not isinstance(ships_data, list):
            raise ValueError("Ожидался список кораблей")
        board = cls()
        for item in ships_data:
            ship = Ship.from_dict(item)
            board.place_ship(ship.row, ship.col, ship.length, ship.orientation)
        if not board.is_fleet_complete():
            raise ValueError("Некорректный состав флота: требуется ровно 10 классических кораблей")
        return board

    def receive_shot(self, row: int, col: int) -> ShotResult:
        """Обрабатывает выстрел по клетке (row, col)."""
        if not self.in_bounds(row, col):
            raise ValueError(f"Координата ({row}, {col}) вне поля")

        state = self.grid[row][col]
        if state in (CellState.MISS, CellState.HIT, CellState.SUNK):
            raise ValueError(f"В клетку ({row}, {col}) уже стреляли")

        if state is CellState.EMPTY:
            self.grid[row][col] = CellState.MISS
            return ShotResult(outcome=ShotOutcome.MISS, coord=(row, col))

        ship = self._cell_to_ship[(row, col)]
        ship.hits.add((row, col))

        if not ship.is_sunk:
            self.grid[row][col] = CellState.HIT
            return ShotResult(outcome=ShotOutcome.HIT, coord=(row, col))

        # Корабль потоплен: помечаем все его палубы SUNK и окружение как MISS
        for sr, sc in ship.cells:
            self.grid[sr][sc] = CellState.SUNK

        auto_misses: list[Coord] = []
        for nr, nc in ship.surrounding_cells(self.size):
            if self.grid[nr][nc] is CellState.EMPTY:
                self.grid[nr][nc] = CellState.MISS
                auto_misses.append((nr, nc))

        all_sunk = all(s.is_sunk for s in self.ships)
        outcome = ShotOutcome.WIN if all_sunk else ShotOutcome.SUNK
        return ShotResult(
            outcome=outcome,
            coord=(row, col),
            sunk_ship=ship,
            auto_misses=tuple(auto_misses),
        )

    def remaining_ship_counts(self) -> dict[int, int]:
        """Возвращает количество непотопленных кораблей каждого размера (4..1)."""
        counts = {4: 0, 3: 0, 2: 0, 1: 0}
        for ship in self.ships:
            if not ship.is_sunk:
                counts[ship.length] = counts.get(ship.length, 0) + 1
        return counts

    def is_defeated(self) -> bool:
        """Возвращает True, если все корабли на доске потоплены."""
        return bool(self.ships) and all(ship.is_sunk for ship in self.ships)

    def to_public_grid(self) -> list[list[str]]:
        """Возвращает сетку для противника (неподбитые корабли скрыты как empty)."""
        public: list[list[str]] = []
        for row in self.grid:
            public.append(
                [
                    CellState.EMPTY.value if cell is CellState.SHIP else cell.value
                    for cell in row
                ]
            )
        return public
