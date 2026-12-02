"""Алгоритмы ИИ для Морского боя: Лёгкий, Средний и Сложный (Heatmap)."""

from __future__ import annotations

import random
from collections import deque
from enum import Enum

from core.board import Board
from core.models import BOARD_SIZE, CellState, Coord


class AIDifficulty(str, Enum):
    """Уровень сложности бота."""

    EASY = "easy"
    MEDIUM = "medium"
    HARD = "hard"

    @property
    def label_ru(self) -> str:
        labels = {
            AIDifficulty.EASY: "Лёгкий",
            AIDifficulty.MEDIUM: "Средний",
            AIDifficulty.HARD: "Сложный",
        }
        return labels[self]


class BattleshipAI:
    """ИИ-противник, использующий только публичную информацию о поле."""

    def __init__(
        self,
        difficulty: AIDifficulty = AIDifficulty.MEDIUM,
        rng: random.Random | None = None,
    ) -> None:
        self.difficulty = difficulty
        self.rng = rng or random.Random()

    def choose_shot_for_board(self, enemy_board: Board) -> Coord:
        """Выбирает выстрел по доске противника без подглядывания скрытых кораблей."""
        public_grid = enemy_board.to_public_grid()
        counts = enemy_board.remaining_ship_counts()
        remaining_lengths: list[int] = []
        for length, count in sorted(counts.items(), reverse=True):
            remaining_lengths.extend([length] * count)
        return self.choose_shot(public_grid, remaining_lengths)

    def choose_shot(
        self,
        public_grid: list[list[str]],
        remaining_lengths: list[int],
    ) -> Coord:
        """Выбирает координату (row, col) на основе публичной сетки."""
        size = len(public_grid)
        unshot = [
            (r, c)
            for r in range(size)
            for c in range(size)
            if public_grid[r][c] == CellState.EMPTY.value
        ]
        if not unshot:
            raise ValueError("Нет доступных клеток для выстрела")

        if self.difficulty is AIDifficulty.EASY:
            return self._choose_easy(public_grid, unshot)

        hit_clusters = self._find_hit_clusters(public_grid)
        for cluster in hit_clusters:
            target_candidates = self._target_candidates(
                public_grid, cluster, remaining_lengths
            )
            if target_candidates:
                return self.rng.choice(target_candidates)

        if self.difficulty is AIDifficulty.MEDIUM:
            return self.rng.choice(unshot)

        return self._choose_by_heatmap(public_grid, remaining_lengths, unshot)

    def _find_hit_clusters(self, public_grid: list[list[str]]) -> list[list[Coord]]:
        """Находит связные группы подбитых (но ещё не потопленных) палуб."""
        size = len(public_grid)
        visited: set[Coord] = set()
        clusters: list[list[Coord]] = []

        for r in range(size):
            for c in range(size):
                if public_grid[r][c] == CellState.HIT.value and (r, c) not in visited:
                    cluster: list[Coord] = []
                    queue: deque[Coord] = deque([(r, c)])
                    visited.add((r, c))
                    while queue:
                        cr, cc = queue.popleft()
                        cluster.append((cr, cc))
                        for dr, dc in ((-1, 0), (1, 0), (0, -1), (0, 1)):
                            nr, nc = cr + dr, cc + dc
                            if (
                                0 <= nr < size
                                and 0 <= nc < size
                                and (nr, nc) not in visited
                                and public_grid[nr][nc] == CellState.HIT.value
                            ):
                                visited.add((nr, nc))
                                queue.append((nr, nc))
                    clusters.append(sorted(cluster))
        return clusters

    def _target_candidates(
        self,
        public_grid: list[list[str]],
        cluster: list[Coord],
        remaining_lengths: list[int],
    ) -> list[Coord]:
        """Возвращает лучшие клетки для добивания раненого корабля."""
        size = len(public_grid)

        if len(cluster) >= 2:
            same_row = all(r == cluster[0][0] for r, _ in cluster)
            if same_row:
                row = cluster[0][0]
                cols = sorted(c for _, c in cluster)
                ends = [(row, cols[0] - 1), (row, cols[-1] + 1)]
            else:
                col = cluster[0][1]
                rows = sorted(r for r, _ in cluster)
                ends = [(rows[0] - 1, col), (rows[-1] + 1, col)]
            valid_ends = [
                (r, c)
                for r, c in ends
                if 0 <= r < size
                and 0 <= c < size
                and public_grid[r][c] == CellState.EMPTY.value
            ]
            if valid_ends:
                return valid_ends

        # Одиночное попадание: проверяем 4 ортогональных соседа
        r0, c0 = cluster[0]
        neighbors = [
            (r0 + dr, c0 + dc)
            for dr, dc in ((-1, 0), (1, 0), (0, -1), (0, 1))
            if 0 <= r0 + dr < size
            and 0 <= c0 + dc < size
            and public_grid[r0 + dr][c0 + dc] == CellState.EMPTY.value
        ]
        if not neighbors or self.difficulty is AIDifficulty.MEDIUM:
            return neighbors

        # Для Сложного ИИ взвешиваем направления по доступному пространству и оставшимся кораблям
        scores: dict[Coord, int] = {n: 0 for n in neighbors}
        max_len = max(remaining_lengths, default=4)
        for nr, nc in neighbors:
            dr, dc = nr - r0, nc - c0
            # Считаем непрерывную цепочку EMPTY/HIT по данной оси (в обе стороны)
            forward = 0
            cr, cc = r0 + dr, c0 + dc
            while (
                0 <= cr < size
                and 0 <= cc < size
                and public_grid[cr][cc] in (CellState.EMPTY.value, CellState.HIT.value)
            ):
                forward += 1
                cr += dr
                cc += dc

            backward = 0
            cr, cc = r0 - dr, c0 - dc
            while (
                0 <= cr < size
                and 0 <= cc < size
                and public_grid[cr][cc] in (CellState.EMPTY.value, CellState.HIT.value)
            ):
                backward += 1
                cr -= dr
                cc -= dc

            axis_span = 1 + forward + backward
            for length in remaining_lengths:
                if 2 <= length <= min(max_len, axis_span):
                    # Точное число размещений корабля длины length, покрывающих (r0, c0) и (nr, nc)
                    max_k = min(backward, length - 2)
                    min_k = max(0, length - 1 - forward)
                    if max_k >= min_k:
                        scores[(nr, nc)] += max_k - min_k + 1

        best_score = max(scores.values(), default=0)
        if best_score <= 0:
            return neighbors
        return [coord for coord, score in scores.items() if score == best_score]

    def _choose_easy(
        self,
        public_grid: list[list[str]],
        unshot: list[Coord],
    ) -> Coord:
        """Новичок: не добивает раненые корабли прицельно и чаще бьёт по краям поля."""
        size = len(public_grid)
        non_hit_adj = [
            (r, c)
            for r, c in unshot
            if not any(
                0 <= r + dr < size
                and 0 <= c + dc < size
                and public_grid[r + dr][c + dc] == CellState.HIT.value
                for dr, dc in ((-1, 0), (1, 0), (0, -1), (0, 1))
            )
        ]
        pool = non_hit_adj if (non_hit_adj and self.rng.random() < 0.92) else unshot
        edges = [
            (r, c)
            for r, c in pool
            if r <= 1 or r >= size - 2 or c <= 1 or c >= size - 2
        ]
        if edges and self.rng.random() < 0.70:
            return self.rng.choice(edges)
        return self.rng.choice(pool)

    def _choose_by_heatmap(
        self,
        public_grid: list[list[str]],
        remaining_lengths: list[int],
        unshot: list[Coord],
    ) -> Coord:
        """Вычисляет вероятностную тепловую карту и выбирает оптимальную клетку."""
        size = len(public_grid)
        heat = [[0 for _ in range(size)] for _ in range(size)]
        multi_deck = [length for length in remaining_lengths if length >= 2]
        lengths = multi_deck if multi_deck else (remaining_lengths or [1])

        for length in lengths:
            if length == 1:
                for r, c in unshot:
                    heat[r][c] += 1
                continue

            # Горизонтальные размещения
            for r in range(size):
                for c in range(size - length + 1):
                    if all(
                        public_grid[r][c + k] == CellState.EMPTY.value
                        for k in range(length)
                    ):
                        for k in range(length):
                            heat[r][c + k] += length

            # Вертикальные размещения
            for r in range(size - length + 1):
                for c in range(size):
                    if all(
                        public_grid[r + k][c] == CellState.EMPTY.value
                        for k in range(length)
                    ):
                        for k in range(length):
                            heat[r + k][c] += length

        max_heat = max(heat[r][c] for r, c in unshot)
        best_cells = [(r, c) for r, c in unshot if heat[r][c] == max_heat]
        return self.rng.choice(best_cells)
