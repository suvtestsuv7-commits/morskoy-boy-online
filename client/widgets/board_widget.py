"""Интерактивное игровое поле 10×10 на QPainter с корпусами кораблей и анимациями."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Any

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import (
    QColor,
    QFont,
    QLinearGradient,
    QMouseEvent,
    QPainter,
    QPen,
    QWheelEvent,
)
from PySide6.QtWidgets import QSizePolicy, QWidget

from core import BOARD_SIZE, COL_LABELS, Board, CellState, Coord, Orientation, Ship


class BoardMode(str, Enum):
    """Режим работы доски."""

    PLACEMENT = "placement"
    OWN_BATTLE = "own_battle"
    ENEMY_BATTLE = "enemy_battle"


@dataclass
class _CellAnimation:
    """Активный визуальный эффект на клетке (рябь воды, вспышка, постановка)."""

    row: int
    col: int
    kind: str  # "miss", "hit", "sunk", "place"
    progress: float = 0.0


class BoardWidget(QWidget):
    """Отрисовывает сетку 10×10, цельные корпуса кораблей, выстрелы и анимации."""

    cell_fired = Signal(int, int)
    ship_placed = Signal(int)
    ship_removed = Signal(int)
    orientation_changed = Signal(str)

    def __init__(
        self,
        mode: BoardMode,
        cell_size: int = 36,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.mode = mode
        self._cell_size = cell_size
        self._header_size = 28
        self._board = Board()
        self._public_grid: list[list[CellState]] = [
            [CellState.EMPTY for _ in range(BOARD_SIZE)] for _ in range(BOARD_SIZE)
        ]
        self._sunk_enemy_ships: list[Ship] = []
        self._revealed_ships: list[Ship] = []
        self._selected_length: int | None = 4
        self._orientation = Orientation.HORIZONTAL
        self._interactive = True
        self._hover_cell: Coord | None = None
        self._last_shot: Coord | None = None
        self._animations_enabled = True
        self._show_last_shot = True

        self._animations: list[_CellAnimation] = []
        self._anim_timer = QTimer(self)
        self._anim_timer.setInterval(30)
        self._anim_timer.timeout.connect(self._step_animations)

        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        total = self._header_size + BOARD_SIZE * self._cell_size + 4
        self.setMinimumSize(total, total)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)

    def sizeHint(self) -> QSize:
        total = self._header_size + BOARD_SIZE * self._cell_size + 4
        return QSize(total, total)

    def set_board(self, board: Board) -> None:
        """Привязывает объект Board (для PLACEMENT и OWN_BATTLE)."""
        self._board = board
        self._animations.clear()
        self._anim_timer.stop()
        self.update()

    def reset_enemy_view(self) -> None:
        """Сбрасывает публичную сетку противника перед новым боем."""
        self._public_grid = [
            [CellState.EMPTY for _ in range(BOARD_SIZE)] for _ in range(BOARD_SIZE)
        ]
        self._sunk_enemy_ships.clear()
        self._revealed_ships.clear()
        self._animations.clear()
        self._anim_timer.stop()
        self._last_shot = None
        self.update()

    def set_last_shot(self, coord: Coord | None) -> None:
        self._last_shot = coord
        self.update()

    def set_selected_length(self, length: int | None) -> None:
        self._selected_length = length
        self.update()

    def set_orientation(self, orientation: Orientation) -> None:
        self._orientation = orientation
        self.update()

    def toggle_orientation(self) -> Orientation:
        self._orientation = self._orientation.toggled()
        self.orientation_changed.emit(self._orientation.value)
        self.update()
        return self._orientation

    def set_interactive(self, enabled: bool) -> None:
        self._interactive = enabled
        if enabled:
            self.setCursor(Qt.CursorShape.PointingHandCursor)
        else:
            self.setCursor(Qt.CursorShape.ArrowCursor)
        self.update()

    def set_animations_enabled(self, enabled: bool) -> None:
        self._animations_enabled = bool(enabled)
        if not self._animations_enabled:
            self._animations.clear()
            self._anim_timer.stop()
            self.update()

    def set_show_last_shot(self, enabled: bool) -> None:
        self._show_last_shot = bool(enabled)
        self.update()

    def trigger_effect(self, cells: list[Coord], kind: str) -> None:
        """Запускает визуальный эффект на заданных клетках."""
        if not self._animations_enabled:
            return
        for r, c in cells:
            if 0 <= r < BOARD_SIZE and 0 <= c < BOARD_SIZE:
                self._animations.append(_CellAnimation(row=r, col=c, kind=kind))
        if self._animations and not self._anim_timer.isActive():
            self._anim_timer.start()
        self.update()

    def _step_animations(self) -> None:
        if not self._animations:
            self._anim_timer.stop()
            return
        remaining: list[_CellAnimation] = []
        for anim in self._animations:
            anim.progress += 0.08
            if anim.progress < 1.0:
                remaining.append(anim)
        self._animations = remaining
        if not self._animations:
            self._anim_timer.stop()
        self.update()

    def apply_enemy_shot(
        self,
        row: int,
        col: int,
        outcome: str,
        auto_misses: list[list[int]] | tuple[Coord, ...],
        sunk_ship: dict[str, Any] | None = None,
    ) -> None:
        """Обновляет публичную сетку противника по результату выстрела."""
        if outcome == "miss":
            self._public_grid[row][col] = CellState.MISS
            self.trigger_effect([(row, col)], "miss")
        elif outcome == "hit":
            self._public_grid[row][col] = CellState.HIT
            self.trigger_effect([(row, col)], "hit")
        elif outcome in ("sunk", "win"):
            if sunk_ship is not None:
                ship = Ship.from_dict(sunk_ship)
                self._sunk_enemy_ships.append(ship)
                for sr, sc in ship.cells:
                    self._public_grid[sr][sc] = CellState.SUNK
                self.trigger_effect(ship.cells, "sunk")
            else:
                self._public_grid[row][col] = CellState.SUNK
                self.trigger_effect([(row, col)], "sunk")
            for mr, mc in auto_misses:
                if self._public_grid[mr][mc] is CellState.EMPTY:
                    self._public_grid[mr][mc] = CellState.MISS
        self._last_shot = (row, col)
        self.update()

    def reveal_ships(self, ships_data: list[dict[str, Any]]) -> None:
        """Показывает ненайденные корабли противника после окончания игры."""
        self._revealed_ships = [Ship.from_dict(item) for item in ships_data]
        self.update()

    def _cell_at_pos(self, pos: QPointF) -> Coord | None:
        x = pos.x() - self._header_size
        y = pos.y() - self._header_size
        if x < 0 or y < 0:
            return None
        col = int(x // self._cell_size)
        row = int(y // self._cell_size)
        if 0 <= row < BOARD_SIZE and 0 <= col < BOARD_SIZE:
            return row, col
        return None

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        cell = self._cell_at_pos(event.position())
        if cell != self._hover_cell:
            self._hover_cell = cell
            self.update()
        super().mouseMoveEvent(event)

    def leaveEvent(self, event) -> None:  # type: ignore[override]
        self._hover_cell = None
        self.update()
        super().leaveEvent(event)

    def wheelEvent(self, event: QWheelEvent) -> None:
        if self.mode is BoardMode.PLACEMENT and self._interactive:
            self.toggle_orientation()
            event.accept()
            return
        super().wheelEvent(event)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if not self._interactive:
            return

        cell = self._cell_at_pos(event.position())
        if self.mode is BoardMode.PLACEMENT:
            if event.button() == Qt.MouseButton.RightButton:
                self.toggle_orientation()
                return
            if event.button() == Qt.MouseButton.LeftButton and cell is not None:
                r, c = cell
                # Клик по уже стоящему кораблю снимает его
                if self._board.grid[r][c] is CellState.SHIP:
                    removed = self._board.remove_ship_at(r, c)
                    if removed is not None:
                        self.ship_removed.emit(removed.length)
                        self.update()
                    return
                if self._selected_length is not None and self._board.can_place_ship(
                    r, c, self._selected_length, self._orientation
                ):
                    length = self._selected_length
                    placed = self._board.place_ship(r, c, length, self._orientation)
                    self.trigger_effect(placed.cells, "place")
                    self.ship_placed.emit(length)
                    self.update()
                return

        if self.mode is BoardMode.ENEMY_BATTLE:
            if event.button() == Qt.MouseButton.LeftButton and cell is not None:
                r, c = cell
                if self._public_grid[r][c] is CellState.EMPTY:
                    self.cell_fired.emit(r, c)

    def keyPressEvent(self, event) -> None:  # type: ignore[override]
        if self.mode is BoardMode.PLACEMENT and self._interactive and event.key() == Qt.Key.Key_R:
            self.toggle_orientation()
            return
        super().keyPressEvent(event)

    def _ship_hull_rect(self, ship: Ship, inset: float = 3.5) -> QRectF:
        cs = self._cell_size
        hs = self._header_size
        cells = ship.cells
        min_r = min(r for r, _ in cells)
        max_r = max(r for r, _ in cells)
        min_c = min(c for _, c in cells)
        max_c = max(c for _, c in cells)
        return QRectF(
            hs + min_c * cs + inset,
            hs + min_r * cs + inset,
            (max_c - min_c + 1) * cs - inset * 2,
            (max_r - min_r + 1) * cs - inset * 2,
        )

    def _draw_ship_hull(
        self,
        painter: QPainter,
        ship: Ship,
        *,
        sunk: bool = False,
        revealed: bool = False,
        hovered_remove: bool = False,
    ) -> None:
        hull_rect = self._ship_hull_rect(ship, inset=3.5)
        radius = min(self._cell_size * 0.28, 10.0)

        if sunk:
            grad = QLinearGradient(hull_rect.topLeft(), hull_rect.bottomRight())
            grad.setColorAt(0.0, QColor("#7F1D1D"))
            grad.setColorAt(1.0, QColor("#450A0A"))
            painter.setBrush(grad)
            painter.setPen(QPen(QColor("#F87171"), 1.8))
        elif revealed:
            painter.setBrush(QColor(20, 184, 166, 95))
            painter.setPen(QPen(QColor("#2DD4BF"), 1.8))
        else:
            grad = QLinearGradient(hull_rect.topLeft(), hull_rect.bottomRight())
            grad.setColorAt(0.0, QColor("#3B82F6"))
            grad.setColorAt(1.0, QColor("#1D4ED8"))
            painter.setBrush(grad)
            border_color = QColor("#FBBF24") if hovered_remove else QColor("#93C5FD")
            border_width = 2.4 if hovered_remove else 1.6
            painter.setPen(QPen(border_color, border_width))

        painter.drawRoundedRect(hull_rect, radius, radius)

        # Палубные акценты (башни/рубки) для живых и раскрытых кораблей
        if not sunk and not revealed:
            cs = self._cell_size
            hs = self._header_size
            dot_color = QColor(191, 219, 254, 110) if not hovered_remove else QColor(253, 224, 71, 160)
            painter.setBrush(dot_color)
            painter.setPen(Qt.PenStyle.NoPen)
            for r, c in ship.cells:
                center = QPointF(hs + (c + 0.5) * cs, hs + (r + 0.5) * cs)
                painter.drawEllipse(center, cs * 0.12, cs * 0.12)

    def paintEvent(self, event) -> None:  # type: ignore[override]
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        cs = self._cell_size
        hs = self._header_size
        board_px = BOARD_SIZE * cs

        # Глубокий морской фон сетки
        ocean_rect = QRectF(hs, hs, board_px, board_px)
        ocean_grad = QLinearGradient(ocean_rect.topLeft(), ocean_rect.bottomRight())
        ocean_grad.setColorAt(0.0, QColor("#0B1A33"))
        ocean_grad.setColorAt(1.0, QColor("#0F2447"))
        painter.fillRect(ocean_rect, ocean_grad)

        # Подписи колонок и строк (с подсветкой наведённой координаты)
        header_font = QFont("Segoe UI", 10, QFont.Weight.Bold)
        painter.setFont(header_font)
        hover_r, hover_c = self._hover_cell if (self._hover_cell and self._interactive) else (-1, -1)
        for idx in range(BOARD_SIZE):
            col_rect = QRectF(hs + idx * cs, 0, cs, hs)
            painter.setPen(QColor("#38BDF8") if idx == hover_c else QColor("#94A3B8"))
            painter.drawText(col_rect, Qt.AlignmentFlag.AlignCenter, COL_LABELS[idx])

            row_rect = QRectF(0, hs + idx * cs, hs, cs)
            painter.setPen(QColor("#38BDF8") if idx == hover_r else QColor("#94A3B8"))
            painter.drawText(row_rect, Qt.AlignmentFlag.AlignCenter, str(idx + 1))

        # Базовая сетка клеток и фоны состояний
        for r in range(BOARD_SIZE):
            for c in range(BOARD_SIZE):
                rect = QRectF(hs + c * cs, hs + r * cs, cs, cs)
                state = (
                    self._public_grid[r][c]
                    if self.mode is BoardMode.ENEMY_BATTLE
                    else self._board.grid[r][c]
                )

                if state is CellState.HIT:
                    painter.fillRect(rect, QColor(124, 45, 18, 175))
                elif state is CellState.SUNK:
                    painter.fillRect(rect, QColor(127, 29, 29, 130))
                elif state is CellState.MISS:
                    painter.fillRect(rect, QColor(19, 38, 68, 135))

                painter.setPen(QPen(QColor("#1B365D"), 1))
                painter.drawRect(rect)

        # Отрисовка цельных корпусов кораблей
        hovered_ship: Ship | None = None
        if self.mode is BoardMode.PLACEMENT and self._hover_cell is not None and self._interactive:
            hovered_ship = self._board.ship_at(*self._hover_cell)

        if self.mode in (BoardMode.PLACEMENT, BoardMode.OWN_BATTLE):
            for ship in self._board.ships:
                self._draw_ship_hull(
                    painter,
                    ship,
                    sunk=ship.is_sunk,
                    hovered_remove=(ship is hovered_ship),
                )
        elif self.mode is BoardMode.ENEMY_BATTLE:
            for ship in self._sunk_enemy_ships:
                self._draw_ship_hull(painter, ship, sunk=True)
            if self._revealed_ships:
                for ship in self._revealed_ships:
                    if not all(self._public_grid[r][c] is CellState.SUNK for r, c in ship.cells):
                        self._draw_ship_hull(painter, ship, revealed=True)

        # Поверх кораблей рисуем маркеры промахов, попаданий и потоплений
        for r in range(BOARD_SIZE):
            for c in range(BOARD_SIZE):
                rect = QRectF(hs + c * cs, hs + r * cs, cs, cs)
                state = (
                    self._public_grid[r][c]
                    if self.mode is BoardMode.ENEMY_BATTLE
                    else self._board.grid[r][c]
                )
                if state is CellState.MISS:
                    center = rect.center()
                    painter.setPen(QPen(QColor(148, 163, 184, 110), 1.3))
                    painter.setBrush(Qt.BrushStyle.NoBrush)
                    painter.drawEllipse(center, cs * 0.22, cs * 0.22)
                    painter.setBrush(QColor("#94A3B8"))
                    painter.setPen(Qt.PenStyle.NoPen)
                    painter.drawEllipse(center, 3.2, 3.2)
                elif state in (CellState.HIT, CellState.SUNK):
                    inner = rect.adjusted(7, 7, -7, -7)
                    if state is CellState.HIT:
                        painter.setBrush(QColor(249, 115, 22, 65))
                        painter.setPen(Qt.PenStyle.NoPen)
                        painter.drawEllipse(rect.center(), cs * 0.34, cs * 0.34)
                    pen_color = QColor("#FB923C") if state is CellState.HIT else QColor("#FCA5A5")
                    painter.setPen(
                        QPen(pen_color, 2.6, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
                    )
                    painter.drawLine(inner.topLeft(), inner.bottomRight())
                    painter.drawLine(inner.topRight(), inner.bottomLeft())

        # Предпросмотр нового корабля при расстановке (скрыт, если навели на свой корабль для снятия)
        if (
            self.mode is BoardMode.PLACEMENT
            and self._hover_cell is not None
            and hovered_ship is None
            and self._selected_length is not None
            and self._interactive
        ):
            hr, hc = self._hover_cell
            valid = self._board.can_place_ship(
                hr, hc, self._selected_length, self._orientation
            )
            preview_ship = Ship(hr, hc, self._selected_length, self._orientation)
            fill_color = QColor(34, 197, 94, 105) if valid else QColor(239, 68, 68, 115)
            border_color = QColor("#4ADE80") if valid else QColor("#F87171")
            for pr, pc in preview_ship.cells:
                if 0 <= pr < BOARD_SIZE and 0 <= pc < BOARD_SIZE:
                    rect = QRectF(hs + pc * cs + 2.5, hs + pr * cs + 2.5, cs - 5, cs - 5)
                    painter.setBrush(fill_color)
                    painter.setPen(QPen(border_color, 1.8))
                    painter.drawRoundedRect(rect, 5, 5)

        # Прицел на поле противника
        if (
            self.mode is BoardMode.ENEMY_BATTLE
            and self._interactive
            and self._hover_cell is not None
        ):
            hr, hc = self._hover_cell
            if self._public_grid[hr][hc] is CellState.EMPTY:
                rect = QRectF(hs + hc * cs + 2, hs + hr * cs + 2, cs - 4, cs - 4)
                painter.setBrush(QColor(56, 189, 248, 45))
                painter.setPen(QPen(QColor("#38BDF8"), 2))
                painter.drawRoundedRect(rect, 5, 5)

                # Тонкое перекрестие в центре прицела
                center = rect.center()
                painter.setPen(QPen(QColor(125, 211, 252, 165), 1.4))
                painter.drawLine(
                    QPointF(center.x() - 5, center.y()),
                    QPointF(center.x() + 5, center.y()),
                )
                painter.drawLine(
                    QPointF(center.x(), center.y() - 5),
                    QPointF(center.x(), center.y() + 5),
                )

        # Анимации выстрелов / всплесков / расстановки
        for anim in self._animations:
            center = QPointF(hs + (anim.col + 0.5) * cs, hs + (anim.row + 0.5) * cs)
            alpha = max(0, int(230 * (1.0 - anim.progress)))
            if anim.kind == "miss":
                radius = cs * (0.18 + 0.42 * anim.progress)
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.setPen(QPen(QColor(125, 211, 252, alpha), 2.0))
                painter.drawEllipse(center, radius, radius)
            elif anim.kind == "hit":
                radius = cs * (0.2 + 0.48 * anim.progress)
                painter.setBrush(QColor(251, 146, 60, alpha // 3))
                painter.setPen(QPen(QColor(251, 191, 36, alpha), 2.4))
                painter.drawEllipse(center, radius, radius)
            elif anim.kind == "sunk":
                radius = cs * (0.22 + 0.52 * anim.progress)
                painter.setBrush(QColor(239, 68, 68, alpha // 3))
                painter.setPen(QPen(QColor(248, 113, 113, alpha), 2.6))
                painter.drawEllipse(center, radius, radius)
            elif anim.kind == "place":
                pad = 2.0 + 4.0 * anim.progress
                rect = QRectF(
                    hs + anim.col * cs + pad,
                    hs + anim.row * cs + pad,
                    cs - pad * 2,
                    cs - pad * 2,
                )
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.setPen(QPen(QColor(74, 222, 128, alpha), 2.0))
                painter.drawRoundedRect(rect, 6, 6)

        # Подсветка последнего выстрела
        if self._show_last_shot and self._last_shot is not None:
            lr, lc = self._last_shot
            rect = QRectF(hs + lc * cs + 1.5, hs + lr * cs + 1.5, cs - 3, cs - 3)
            painter.setPen(QPen(QColor("#FACC15"), 2.2))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRoundedRect(rect, 4, 4)

        # Внешняя рамка поля
        painter.setPen(QPen(QColor("#38BDF8"), 1.6))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRect(ocean_rect)
