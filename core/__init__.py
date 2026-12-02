"""Игровое ядро классического Морского боя 10×10."""

from .board import Board
from .models import (
    BOARD_SIZE,
    COL_LABELS,
    FLEET_SIZES,
    CellState,
    Coord,
    Orientation,
    Ship,
    ShotOutcome,
    ShotResult,
    format_coord,
    parse_coord,
)

__all__ = [
    "BOARD_SIZE",
    "COL_LABELS",
    "FLEET_SIZES",
    "Board",
    "CellState",
    "Coord",
    "Orientation",
    "Ship",
    "ShotOutcome",
    "ShotResult",
    "format_coord",
    "parse_coord",
]
