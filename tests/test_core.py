"""Юнит-тесты игрового ядра (core)."""

import random
import pytest

from core import (
    BOARD_SIZE,
    FLEET_SIZES,
    Board,
    CellState,
    Orientation,
    ShotOutcome,
    format_coord,
    parse_coord,
)


def test_coord_formatting_and_parsing():
    assert format_coord((0, 0)) == "А1"
    assert format_coord((9, 9)) == "К10"
    assert parse_coord("а1") == (0, 0)
    assert parse_coord("К10") == (9, 9)

    with pytest.raises(ValueError):
        parse_coord("Z1")
    with pytest.raises(ValueError):
        parse_coord("А11")


def test_place_ship_and_adjacency_rules():
    board = Board()
    board.place_ship(2, 2, 3, Orientation.HORIZONTAL)  # (2,2), (2,3), (2,4)

    # Нельзя ставить вплотную по горизонтали, вертикали и по диагонали
    assert not board.can_place_ship(1, 1, 1, Orientation.HORIZONTAL)  # диагональ
    assert not board.can_place_ship(3, 3, 2, Orientation.VERTICAL)    # касание снизу
    assert not board.can_place_ship(2, 5, 1, Orientation.HORIZONTAL)  # касание справа

    # Можно через одну клетку
    assert board.can_place_ship(0, 2, 2, Orientation.HORIZONTAL)
    assert board.can_place_ship(4, 2, 2, Orientation.HORIZONTAL)


def test_random_fleet_placement_and_validation():
    board = Board()
    board.place_fleet_randomly(rng=random.Random(42))

    assert board.is_fleet_complete()
    assert board.missing_ship_sizes() == []
    assert len(board.ships) == len(FLEET_SIZES)

    # Проверка round-trip через экспорт/импорт (имитация проверки сервером)
    exported = board.export_ships()
    restored = Board.from_ships_data(exported)
    assert restored.is_fleet_complete()


def test_from_ships_data_rejects_invalid_fleet():
    board = Board()
    board.place_fleet_randomly(rng=random.Random(7))
    exported = board.export_ships()

    # Убираем один корабль — должно отклониться
    with pytest.raises(ValueError):
        Board.from_ships_data(exported[:-1])

    # Касание кораблей
    bad_ships = [
        {"row": 0, "col": 0, "length": 4, "orientation": "H"},
        {"row": 1, "col": 0, "length": 3, "orientation": "H"},
    ]
    with pytest.raises(ValueError):
        Board.from_ships_data(bad_ships)


def test_shot_miss_hit_sunk_auto_misses_and_win():
    board = Board()
    # Разместим упрощённо 2 корабля через place_ship
    board.place_ship(0, 0, 2, Orientation.HORIZONTAL)  # (0,0), (0,1)
    board.place_ship(5, 5, 1, Orientation.HORIZONTAL)  # (5,5)

    # Промах
    res_miss = board.receive_shot(9, 9)
    assert res_miss.outcome is ShotOutcome.MISS
    assert not res_miss.keeps_turn
    assert board.grid[9][9] is CellState.MISS

    # Повторный выстрел запрещён
    with pytest.raises(ValueError):
        board.receive_shot(9, 9)

    # Попадание в 2-палубный
    res_hit = board.receive_shot(0, 0)
    assert res_hit.outcome is ShotOutcome.HIT
    assert res_hit.keeps_turn
    assert board.grid[0][0] is CellState.HIT

    # Потопление 2-палубного -> автопромахи вокруг (0,2), (1,0), (1,1), (1,2)
    res_sunk = board.receive_shot(0, 1)
    assert res_sunk.outcome is ShotOutcome.SUNK
    assert res_sunk.keeps_turn
    assert set(res_sunk.auto_misses) == {(0, 2), (1, 0), (1, 1), (1, 2)}
    for r, c in res_sunk.auto_misses:
        assert board.grid[r][c] is CellState.MISS
    assert board.grid[0][0] is CellState.SUNK
    assert board.grid[0][1] is CellState.SUNK

    # Потопление последнего корабля -> WIN
    res_win = board.receive_shot(5, 5)
    assert res_win.outcome is ShotOutcome.WIN
    assert board.is_defeated()


def test_public_grid_hides_unhit_ships():
    board = Board()
    board.place_ship(0, 0, 2, Orientation.HORIZONTAL)
    public = board.to_public_grid()
    assert public[0][0] == CellState.EMPTY.value
    assert public[0][1] == CellState.EMPTY.value

    board.receive_shot(0, 0)
    public_after = board.to_public_grid()
    assert public_after[0][0] == CellState.HIT.value
    assert public_after[0][1] == CellState.EMPTY.value
    assert len(public_after) == BOARD_SIZE


def test_ship_at_and_from_dict_validation():
    from core.models import Ship

    board = Board()
    ship = board.place_ship(3, 4, 2, Orientation.VERTICAL)
    assert board.ship_at(3, 4) is ship
    assert board.ship_at(4, 4) is ship
    assert board.ship_at(0, 0) is None
    assert board.remove_ship_at(3, 4) is ship
    assert board.ship_at(4, 4) is None

    for bad in (
        "not a dict",
        {"row": 0, "col": 0, "length": 2},
        {"row": True, "col": 0, "length": 2, "orientation": "H"},
        {"row": 0, "col": 1.5, "length": 2, "orientation": "H"},
        {"row": 0, "col": 0, "length": 2, "orientation": "DIAG"},
    ):
        with pytest.raises((ValueError, TypeError)):
            Ship.from_dict(bad)  # type: ignore[arg-type]
