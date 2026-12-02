"""Тесты для всех уровней ИИ."""

import random

from ai import AIDifficulty, BattleshipAI
from core import Board, Orientation, ShotOutcome


def _play_full_game(difficulty: AIDifficulty, seed: int) -> int:
    rng = random.Random(seed)
    board = Board()
    board.place_fleet_randomly(rng=rng)
    bot = BattleshipAI(difficulty=difficulty, rng=random.Random(seed + 100))

    shots = 0
    while not board.is_defeated():
        r, c = bot.choose_shot_for_board(board)
        res = board.receive_shot(r, c)
        shots += 1
        assert shots <= 100
        if res.outcome is ShotOutcome.WIN:
            break
    assert board.is_defeated()
    return shots


def test_all_ai_difficulties_finish_game():
    for diff in (AIDifficulty.EASY, AIDifficulty.MEDIUM, AIDifficulty.HARD):
        shots = _play_full_game(diff, seed=123)
        assert 20 <= shots <= 100


def test_hard_ai_outperforms_easy_on_average():
    easy_total = sum(_play_full_game(AIDifficulty.EASY, seed=i) for i in range(15))
    medium_total = sum(_play_full_game(AIDifficulty.MEDIUM, seed=i) for i in range(15))
    hard_total = sum(_play_full_game(AIDifficulty.HARD, seed=i) for i in range(15))
    assert hard_total < easy_total
    assert medium_total < easy_total
    # Лёгкий ИИ должен ощутимо уступать среднему (минимум на 10+ выстрелов за игру в среднем)
    assert (easy_total - medium_total) / 15 >= 10.0


def test_easy_ai_does_not_reliably_finish_damaged_ship():
    grid = [["empty" for _ in range(10)] for _ in range(10)]
    grid[5][5] = "hit"
    neighbors = {(4, 5), (6, 5), (5, 4), (5, 6)}

    bot = BattleshipAI(difficulty=AIDifficulty.EASY, rng=random.Random(99))
    hits_on_neighbor = sum(
        1 for _ in range(40) if bot.choose_shot(grid, [3]) in neighbors
    )
    assert hits_on_neighbor < 10


def test_medium_ai_finishes_damaged_ship():
    board = Board()
    board.place_ship(4, 4, 3, Orientation.HORIZONTAL)  # (4,4), (4,5), (4,6)
    board.receive_shot(4, 5)  # Попадание в середину

    bot = BattleshipAI(difficulty=AIDifficulty.MEDIUM, rng=random.Random(1))
    r, c = bot.choose_shot_for_board(board)
    assert (r, c) in {(3, 5), (5, 5), (4, 4), (4, 6)}


def test_hard_ai_prefers_open_axis_for_damaged_ship():
    # Попадание в (0, 0): сверху/слева край доски, справа (0, 1) — промах,
    # поэтому оставшийся 3-палубный корабль может стоять только вертикально вниз (1, 0).
    grid = [["empty" for _ in range(10)] for _ in range(10)]
    grid[0][0] = "hit"
    grid[0][1] = "miss"

    bot = BattleshipAI(difficulty=AIDifficulty.HARD, rng=random.Random(42))
    assert bot.choose_shot(grid, [3]) == (1, 0)


def test_hard_ai_handles_multiple_hit_clusters():
    grid = [["empty" for _ in range(10)] for _ in range(10)]
    # Первый кластер заблокирован со всех сторон, второй имеет соседа (5, 6)
    grid[0][0] = "hit"
    grid[0][1] = "miss"
    grid[1][0] = "miss"
    grid[5][5] = "hit"
    grid[4][5] = "miss"
    grid[6][5] = "miss"
    grid[5][4] = "miss"

    bot = BattleshipAI(difficulty=AIDifficulty.HARD, rng=random.Random(7))
    assert bot.choose_shot(grid, [2]) == (5, 6)
