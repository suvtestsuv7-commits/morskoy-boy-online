"""Панели выбора кораблей при расстановке и отображения остатка флота в бою."""

from __future__ import annotations

from collections import Counter

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget


SHIP_NAMES = {
    4: "4-палубный (Линкор)",
    3: "3-палубный (Крейсер)",
    2: "2-палубный (Эсминец)",
    1: "1-палубный (Катер)",
}


class FleetPlacementPanel(QFrame):
    """Панель выбора типа корабля для ручной расстановки."""

    ship_selected = Signal(object)  # int | None

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("Card")
        self._selected_length: int | None = 4
        self._buttons: dict[int, QPushButton] = {}

        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 14, 14, 14)
        layout.setSpacing(8)

        header_row = QHBoxLayout()
        title = QLabel("Доступные корабли")
        title.setObjectName("SectionTitle")
        header_row.addWidget(title)
        header_row.addStretch()
        self._total_lbl = QLabel("0 / 10")
        self._total_lbl.setStyleSheet("color: #38BDF8; font-weight: 700; background: transparent;")
        header_row.addWidget(self._total_lbl)
        layout.addLayout(header_row)

        hint = QLabel(
            "ЛКМ по клетке — поставить, ЛКМ по кораблю — убрать.\n"
            "ПКМ, колёсико или R / Пробел — повернуть."
        )
        hint.setStyleSheet("color: #94A3B8; font-size: 12px; background: transparent;")
        hint.setWordWrap(True)
        layout.addWidget(hint)

        for length in (4, 3, 2, 1):
            btn = QPushButton()
            btn.setMinimumHeight(38)
            btn.clicked.connect(lambda _=False, l=length: self.select_length(l))
            self._buttons[length] = btn
            layout.addWidget(btn)

        layout.addStretch()
        self.update_missing([])

    def select_length(self, length: int | None) -> None:
        self._selected_length = length
        self._refresh_styles()
        self.ship_selected.emit(length)

    def update_missing(self, missing_sizes: list[int]) -> None:
        counts = Counter(missing_sizes)
        placed_count = 10 - len(missing_sizes)
        self._total_lbl.setText(f"{placed_count} / 10")
        self._total_lbl.setStyleSheet(
            "color: #4ADE80; font-weight: 700; background: transparent;"
            if placed_count == 10
            else "color: #38BDF8; font-weight: 700; background: transparent;"
        )

        if self._selected_length is not None and counts.get(self._selected_length, 0) == 0:
            next_available = next((l for l in (4, 3, 2, 1) if counts.get(l, 0) > 0), None)
            self._selected_length = next_available
            self.ship_selected.emit(next_available)

        for length in (4, 3, 2, 1):
            rem = counts.get(length, 0)
            decks = "■" * length
            btn = self._buttons[length]
            btn.setText(f"{decks:<4}  {SHIP_NAMES[length]}  ·  {rem} шт.")
            btn.setEnabled(rem > 0)

        self._refresh_styles()

    def _refresh_styles(self) -> None:
        for length, btn in self._buttons.items():
            is_sel = btn.isEnabled() and length == self._selected_length
            btn.setProperty("selected", "true" if is_sel else "false")
            btn.style().unpolish(btn)
            btn.style().polish(btn)


class FleetStatusBar(QFrame):
    """Компактная строка оставшихся непотопленных кораблей для боя."""

    def __init__(self, title: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("Card")
        layout = QHBoxLayout(self)
        layout.setContentsMargins(10, 7, 10, 7)
        layout.setSpacing(6)

        self._title_lbl = QLabel(title)
        self._title_lbl.setStyleSheet("font-weight: 700; color: #E2E8F0; background: transparent;")
        layout.addWidget(self._title_lbl)

        self._badges: dict[int, QLabel] = {}
        for size in (4, 3, 2, 1):
            lbl = QLabel()
            lbl.setStyleSheet(
                "padding: 2px 6px; border-radius: 6px; font-size: 12px; font-weight: 700;"
            )
            self._badges[size] = lbl
            layout.addWidget(lbl)

        layout.addStretch()
        self._total_lbl = QLabel()
        self._total_lbl.setStyleSheet("font-size: 12px; font-weight: 700; color: #94A3B8; background: transparent;")
        layout.addWidget(self._total_lbl)

        self.set_counts({4: 1, 3: 2, 2: 3, 1: 4})

    def set_counts(self, counts: dict[int, int] | dict[str, int]) -> None:
        normalized = {int(k): int(v) for k, v in counts.items()}
        total = 0
        for size in (4, 3, 2, 1):
            cnt = normalized.get(size, 0)
            total += cnt
            lbl = self._badges[size]
            lbl.setText(f"{size}п×{cnt}")
            if cnt > 0:
                lbl.setStyleSheet(
                    "padding: 2px 7px; border-radius: 6px; font-size: 12px; font-weight: 700;"
                    "background-color: #0C4A6E; color: #7DD3FC; border: 1px solid #0284C7;"
                )
            else:
                lbl.setStyleSheet(
                    "padding: 2px 7px; border-radius: 6px; font-size: 12px; font-weight: 600;"
                    "background-color: #0F172A; color: #475569; border: 1px solid #1E293B;"
                )
        self._total_lbl.setText(f"({total}/10)")
