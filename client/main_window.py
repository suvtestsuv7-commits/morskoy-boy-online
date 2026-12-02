"""Главное окно ПК-приложения «Морской бой»."""

from __future__ import annotations

from enum import Enum
from typing import Any

from PySide6.QtCore import QSettings, Qt, QTimer
from PySide6.QtGui import QColor, QIcon, QKeySequence, QPainter, QPen, QPixmap, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QStackedWidget,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from ai import AIDifficulty, BattleshipAI
from core import Board, Orientation, ShotOutcome, format_coord

from .network import LocalServerHost, NetworkClient
from .settings_dialog import DEFAULT_SERVER_URL, GameSettings, SettingsDialog
from .sound import SoundManager
from .styles import APP_STYLESHEET
from .widgets import BoardMode, BoardWidget, FleetPlacementPanel, FleetStatusBar


def _as_bool(value: Any, default: bool = True) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    if isinstance(value, str):
        lowered = value.strip().lower()
        if lowered in ("true", "1", "yes", "on"):
            return True
        if lowered in ("false", "0", "no", "off"):
            return False
    return default


def _as_int(value: Any, default: int) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


class GameMode(str, Enum):
    NONE = "none"
    AI = "ai"
    ONLINE = "online"


def _build_app_icon() -> QIcon:
    """Создаёт программную иконку окна в морском стиле."""
    pixmap = QPixmap(64, 64)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)

    painter.setBrush(QColor("#0E1730"))
    painter.setPen(QPen(QColor("#38BDF8"), 3))
    painter.drawRoundedRect(4, 4, 56, 56, 14, 14)

    # Кольца радара
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.setPen(QPen(QColor(56, 189, 248, 120), 2))
    painter.drawEllipse(14, 14, 36, 36)
    painter.drawEllipse(23, 23, 18, 18)

    # Перекрестие и цель
    painter.setPen(QPen(QColor("#38BDF8"), 2))
    painter.drawLine(32, 10, 32, 54)
    painter.drawLine(10, 32, 54, 32)
    painter.setBrush(QColor("#F97316"))
    painter.setPen(Qt.PenStyle.NoPen)
    painter.drawEllipse(38, 20, 9, 9)
    painter.end()
    return QIcon(pixmap)


class MainWindow(QMainWindow):
    """Управляет экранами: Меню -> Лобби -> Расстановка -> Бой."""

    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("Морской бой — ПК-издание")
        self.setWindowIcon(_build_app_icon())
        self.resize(1160, 760)
        self.setMinimumSize(1040, 700)
        self.setStyleSheet(APP_STYLESHEET)

        self._settings = QSettings("BattleshipPC", "Battleship")
        self._game_settings = self._load_settings()
        self._sound = SoundManager(
            enabled=self._game_settings.sfx_enabled,
            sfx_volume=self._game_settings.sfx_volume / 100.0,
            music_enabled=self._game_settings.music_enabled,
            music_volume=self._game_settings.music_volume / 100.0,
            parent=self,
        )
        self._network = NetworkClient(self)
        self._local_server = LocalServerHost(port=8000)

        self._game_mode = GameMode.NONE
        self._player_board = Board()
        self._ai_board = Board()
        self._ai_bot = BattleshipAI(AIDifficulty.MEDIUM)
        self._ai_timer = QTimer(self)
        self._ai_timer.setSingleShot(True)
        self._ai_timer.timeout.connect(self._ai_take_turn)

        self._your_turn = False
        self._battle_finished = False
        self._opponent_name = "Противник"
        self._pending_action: dict[str, Any] | None = None
        self._current_room_code = ""
        self._using_local_host = False
        self._player_shots = 0
        self._player_hits = 0
        self._enemy_shots = 0
        self._enemy_hits = 0

        self._build_ui()
        self._apply_settings(self._game_settings, save=False)
        self._connect_network_signals()
        self._sound.play_music("menu")

    def _build_ui(self) -> None:
        root = QWidget()
        root_layout = QVBoxLayout(root)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)

        # Верхняя панель
        header = QFrame()
        header.setObjectName("HeaderBar")
        header_layout = QHBoxLayout(header)
        header_layout.setContentsMargins(20, 10, 20, 10)

        logo = QLabel("⚓ МОРСКОЙ БОЙ")
        logo.setStyleSheet(
            "font-size: 20px; font-weight: 800; color: #38BDF8; background: transparent;"
        )
        header_layout.addWidget(logo)

        self._header_mode_lbl = QLabel("Главное меню")
        self._header_mode_lbl.setStyleSheet(
            "color: #94A3B8; font-weight: 600; margin-left: 12px; background: transparent;"
        )
        header_layout.addWidget(self._header_mode_lbl)
        header_layout.addStretch()

        self._music_btn = QPushButton("🎵 Музыка: Вкл")
        self._music_btn.clicked.connect(self._toggle_music)
        header_layout.addWidget(self._music_btn)

        self._sound_btn = QPushButton("🔊 Звук: Вкл")
        self._sound_btn.clicked.connect(self._toggle_sound)
        header_layout.addWidget(self._sound_btn)

        settings_btn = QPushButton("⚙ Настройки")
        settings_btn.clicked.connect(self._open_settings)
        header_layout.addWidget(settings_btn)

        rules_btn = QPushButton("❓ Правила")
        rules_btn.clicked.connect(self._show_rules_dialog)
        header_layout.addWidget(rules_btn)

        root_layout.addWidget(header)

        # Стек экранов
        self._stack = QStackedWidget()
        root_layout.addWidget(self._stack, 1)

        self._menu_page = self._create_menu_page()
        self._lobby_page = self._create_lobby_page()
        self._placement_page = self._create_placement_page()
        self._battle_page = self._create_battle_page()

        self._stack.addWidget(self._menu_page)       # 0
        self._stack.addWidget(self._lobby_page)      # 1
        self._stack.addWidget(self._placement_page)  # 2
        self._stack.addWidget(self._battle_page)     # 3

        self.setCentralWidget(root)

    # ------------------------------------------------------------------
    # Экран 0: Главное меню
    # ------------------------------------------------------------------
    def _create_menu_page(self) -> QWidget:
        page = QWidget()
        outer = QVBoxLayout(page)
        outer.setContentsMargins(40, 30, 40, 30)
        outer.setSpacing(20)

        title = QLabel("Добро пожаловать на борт!")
        title.setObjectName("TitleLabel")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        outer.addWidget(title)

        subtitle = QLabel("Классический морской бой 10×10 — одиночная игра против ИИ или дуэль с другом онлайн")
        subtitle.setObjectName("SubtitleLabel")
        subtitle.setAlignment(Qt.AlignmentFlag.AlignCenter)
        outer.addWidget(subtitle)

        cards_row = QHBoxLayout()
        cards_row.setSpacing(24)

        # Карточка ИИ
        ai_card = QFrame()
        ai_card.setObjectName("Card")
        ai_layout = QVBoxLayout(ai_card)
        ai_layout.setContentsMargins(24, 24, 24, 24)
        ai_layout.setSpacing(14)

        ai_title = QLabel("🤖 Игра против ИИ")
        ai_title.setObjectName("SectionTitle")
        ai_layout.addWidget(ai_title)

        ai_desc = QLabel(
            "Тренируйтесь против компьютера.\n"
            "• Лёгкий — случайные выстрелы\n"
            "• Средний — добивание раненых кораблей\n"
            "• Сложный — вероятностная тепловая карта"
        )
        ai_desc.setStyleSheet("color: #94A3B8; background: transparent;")
        ai_desc.setWordWrap(True)
        ai_layout.addWidget(ai_desc)

        diff_row = QHBoxLayout()
        diff_lbl = QLabel("Сложность:")
        diff_lbl.setStyleSheet("background: transparent;")
        self._ai_diff_combo = QComboBox()
        self._ai_diff_combo.addItem("Лёгкий", AIDifficulty.EASY)
        self._ai_diff_combo.addItem("Средний", AIDifficulty.MEDIUM)
        self._ai_diff_combo.addItem("Сложный", AIDifficulty.HARD)
        self._ai_diff_combo.setCurrentIndex(1)
        diff_row.addWidget(diff_lbl)
        diff_row.addWidget(self._ai_diff_combo, 1)
        ai_layout.addLayout(diff_row)

        ai_layout.addStretch()
        start_ai_btn = QPushButton("Играть с ИИ")
        start_ai_btn.setObjectName("PrimaryBtn")
        start_ai_btn.setMinimumHeight(44)
        start_ai_btn.clicked.connect(self._start_ai_mode)
        ai_layout.addWidget(start_ai_btn)

        # Карточка Онлайн
        online_card = QFrame()
        online_card.setObjectName("Card")
        on_layout = QVBoxLayout(online_card)
        on_layout.setContentsMargins(24, 24, 24, 24)
        on_layout.setSpacing(12)

        on_title = QLabel("🌐 Игра с другом (Онлайн)")
        on_title.setObjectName("SectionTitle")
        on_layout.addWidget(on_title)

        name_row = QHBoxLayout()
        name_lbl = QLabel("Ваше имя:")
        name_lbl.setStyleSheet("background: transparent;")
        self._name_input = QLineEdit(str(self._settings.value("player_name", "Капитан")))
        self._name_input.setMaxLength(20)
        name_row.addWidget(name_lbl)
        name_row.addWidget(self._name_input, 1)
        on_layout.addLayout(name_row)

        srv_row = QHBoxLayout()
        srv_lbl = QLabel("Сервер:")
        srv_lbl.setStyleSheet("background: transparent;")
        default_url = self._game_settings.server_url
        self._server_url_input = QLineEdit(default_url)
        self._server_url_input.setPlaceholderText(DEFAULT_SERVER_URL)
        srv_row.addWidget(srv_lbl)
        srv_row.addWidget(self._server_url_input, 1)
        on_layout.addLayout(srv_row)

        self._host_local_chk = QCheckBox(
            "Запустить встроенный сервер на этом ПК (для LAN / Radmin VPN)"
        )
        self._host_local_chk.toggled.connect(self._on_local_host_toggled)
        on_layout.addWidget(self._host_local_chk)

        create_room_btn = QPushButton("Создать комнату")
        create_room_btn.setObjectName("SuccessBtn")
        create_room_btn.setMinimumHeight(42)
        create_room_btn.clicked.connect(self._create_online_room)
        on_layout.addWidget(create_room_btn)

        join_row = QHBoxLayout()
        self._room_code_input = QLineEdit()
        self._room_code_input.setPlaceholderText("Код комнаты (напр. A7K2)")
        self._room_code_input.setMaxLength(8)
        join_btn = QPushButton("Войти по коду")
        join_btn.setObjectName("PrimaryBtn")
        join_btn.setMinimumHeight(40)
        join_btn.clicked.connect(self._join_online_room)
        join_row.addWidget(self._room_code_input, 1)
        join_row.addWidget(join_btn)
        on_layout.addLayout(join_row)

        cards_row.addWidget(ai_card, 1)
        cards_row.addWidget(online_card, 1)
        outer.addLayout(cards_row, 1)

        return page

    # ------------------------------------------------------------------
    # Экран 1: Онлайн-лобби
    # ------------------------------------------------------------------
    def _create_lobby_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setAlignment(Qt.AlignmentFlag.AlignCenter)

        card = QFrame()
        card.setObjectName("Card")
        card.setFixedWidth(520)
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(32, 32, 32, 32)
        card_layout.setSpacing(18)

        self._lobby_title_lbl = QLabel("Ожидание подключения...")
        self._lobby_title_lbl.setObjectName("SectionTitle")
        self._lobby_title_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        card_layout.addWidget(self._lobby_title_lbl)

        self._lobby_code_lbl = QLabel("----")
        self._lobby_code_lbl.setObjectName("RoomCodeLabel")
        self._lobby_code_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        card_layout.addWidget(self._lobby_code_lbl)

        self._copy_code_btn = QPushButton("📋 Скопировать код комнаты")
        self._copy_code_btn.clicked.connect(self._copy_room_code)
        card_layout.addWidget(self._copy_code_btn)

        self._lobby_ip_lbl = QLabel("")
        self._lobby_ip_lbl.setStyleSheet(
            "color: #7DD3FC; font-size: 13px; background: transparent;"
        )
        self._lobby_ip_lbl.setWordWrap(True)
        self._lobby_ip_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._lobby_ip_lbl.hide()
        card_layout.addWidget(self._lobby_ip_lbl)

        self._lobby_status_lbl = QLabel("Отправьте этот код другу, чтобы он присоединился.")
        self._lobby_status_lbl.setStyleSheet("color: #94A3B8; background: transparent;")
        self._lobby_status_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._lobby_status_lbl.setWordWrap(True)
        card_layout.addWidget(self._lobby_status_lbl)

        cancel_btn = QPushButton("Отменить и вернуться в меню")
        cancel_btn.setObjectName("DangerBtn")
        cancel_btn.clicked.connect(self._return_to_menu)
        card_layout.addWidget(cancel_btn)

        layout.addWidget(card)
        return page

    # ------------------------------------------------------------------
    # Экран 2: Расстановка кораблей
    # ------------------------------------------------------------------
    def _create_placement_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(24, 18, 24, 18)
        layout.setSpacing(14)

        top_bar = QHBoxLayout()
        self._placement_status_lbl = QLabel("Расставьте ваш флот (10 кораблей)")
        self._placement_status_lbl.setObjectName("StatusBadge")
        top_bar.addWidget(self._placement_status_lbl, 1)

        back_btn = QPushButton("← В меню")
        back_btn.clicked.connect(self._return_to_menu)
        top_bar.addWidget(back_btn)
        layout.addLayout(top_bar)

        center = QHBoxLayout()
        center.setSpacing(24)

        self._placement_board = BoardWidget(BoardMode.PLACEMENT, cell_size=42)
        self._placement_board.ship_placed.connect(self._on_ship_placed)
        self._placement_board.ship_removed.connect(self._on_ship_removed)
        self._placement_board.orientation_changed.connect(self._on_orientation_changed)

        board_wrap = QVBoxLayout()
        board_wrap.addWidget(self._placement_board, alignment=Qt.AlignmentFlag.AlignCenter)
        center.addLayout(board_wrap)

        right_col = QVBoxLayout()
        right_col.setSpacing(12)

        self._fleet_placement_panel = FleetPlacementPanel()
        self._fleet_placement_panel.ship_selected.connect(
            self._placement_board.set_selected_length
        )
        right_col.addWidget(self._fleet_placement_panel, 1)

        controls_card = QFrame()
        controls_card.setObjectName("Card")
        ctrl_layout = QVBoxLayout(controls_card)
        ctrl_layout.setContentsMargins(14, 14, 14, 14)
        ctrl_layout.setSpacing(8)

        self._rotate_btn = QPushButton("🔄 Повернуть: Горизонтально (R / ПКМ)")
        self._rotate_btn.clicked.connect(self._placement_board.toggle_orientation)
        ctrl_layout.addWidget(self._rotate_btn)

        btn_row = QHBoxLayout()
        self._random_btn = QPushButton("🎲 Случайно")
        self._random_btn.clicked.connect(self._randomize_fleet)
        self._clear_btn = QPushButton("🗑 Очистить")
        self._clear_btn.clicked.connect(self._clear_fleet)
        btn_row.addWidget(self._random_btn)
        btn_row.addWidget(self._clear_btn)
        ctrl_layout.addLayout(btn_row)

        self._ready_btn = QPushButton("⚔ В бой!")
        self._ready_btn.setObjectName("SuccessBtn")
        self._ready_btn.setMinimumHeight(46)
        self._ready_btn.setEnabled(False)
        self._ready_btn.clicked.connect(self._confirm_placement)
        ctrl_layout.addWidget(self._ready_btn)

        right_col.addWidget(controls_card)
        center.addLayout(right_col, 1)
        layout.addLayout(center, 1)

        for key in (Qt.Key.Key_R, Qt.Key.Key_Space):
            shortcut = QShortcut(QKeySequence(key), page)
            shortcut.setContext(Qt.ShortcutContext.WindowShortcut)
            shortcut.activated.connect(self._rotate_placement_if_active)

        return page

    # ------------------------------------------------------------------
    # Экран 3: Бой
    # ------------------------------------------------------------------
    def _create_battle_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(20, 14, 20, 14)
        layout.setSpacing(12)

        top_bar = QHBoxLayout()
        self._turn_badge = QLabel("Бой начинается...")
        self._turn_badge.setObjectName("StatusBadge")
        top_bar.addWidget(self._turn_badge, 1)

        self._rematch_btn = QPushButton("🔁 Реванш")
        self._rematch_btn.setObjectName("SuccessBtn")
        self._rematch_btn.hide()
        self._rematch_btn.clicked.connect(self._request_rematch)
        top_bar.addWidget(self._rematch_btn)

        exit_btn = QPushButton("← Выйти в меню")
        exit_btn.clicked.connect(self._return_to_menu)
        top_bar.addWidget(exit_btn)
        layout.addLayout(top_bar)

        # Поля и боковая панель лога/чата
        main_row = QHBoxLayout()
        main_row.setSpacing(18)

        boards_area = QHBoxLayout()
        boards_area.setSpacing(20)

        own_col = QVBoxLayout()
        own_lbl = QLabel("🛡 Ваше поле")
        own_lbl.setObjectName("SectionTitle")
        own_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._own_battle_board = BoardWidget(BoardMode.OWN_BATTLE, cell_size=33)
        self._own_fleet_bar = FleetStatusBar("Ваш флот:")
        own_col.addWidget(own_lbl)
        own_col.addWidget(self._own_battle_board, alignment=Qt.AlignmentFlag.AlignCenter)
        own_col.addWidget(self._own_fleet_bar)

        enemy_col = QVBoxLayout()
        self._enemy_title_lbl = QLabel("🎯 Поле противника")
        self._enemy_title_lbl.setObjectName("SectionTitle")
        self._enemy_title_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._enemy_battle_board = BoardWidget(BoardMode.ENEMY_BATTLE, cell_size=33)
        self._enemy_battle_board.cell_fired.connect(self._on_player_fired)
        self._enemy_fleet_bar = FleetStatusBar("Флот врага:")
        enemy_col.addWidget(self._enemy_title_lbl)
        enemy_col.addWidget(self._enemy_battle_board, alignment=Qt.AlignmentFlag.AlignCenter)
        enemy_col.addWidget(self._enemy_fleet_bar)

        boards_area.addLayout(own_col)
        boards_area.addLayout(enemy_col)
        main_row.addLayout(boards_area)

        # Правая панель: журнал боя + чат для онлайна
        side_panel = QFrame()
        side_panel.setObjectName("Card")
        side_panel.setMinimumWidth(240)
        side_layout = QVBoxLayout(side_panel)
        side_layout.setContentsMargins(12, 12, 12, 12)
        side_layout.setSpacing(8)

        log_lbl = QLabel("📜 Журнал боя")
        log_lbl.setStyleSheet("font-weight: 700; color: #F8FAFC; background: transparent;")
        side_layout.addWidget(log_lbl)

        self._battle_log = QTextEdit()
        self._battle_log.setReadOnly(True)
        side_layout.addWidget(self._battle_log, 1)

        self._chat_container = QWidget()
        self._chat_container.setStyleSheet("background: transparent;")
        chat_layout = QHBoxLayout(self._chat_container)
        chat_layout.setContentsMargins(0, 0, 0, 0)
        self._chat_input = QLineEdit()
        self._chat_input.setPlaceholderText("Сообщение другу...")
        self._chat_input.setMaxLength(200)
        self._chat_input.returnPressed.connect(self._send_chat)
        chat_send_btn = QPushButton("➤")
        chat_send_btn.setObjectName("PrimaryBtn")
        chat_send_btn.clicked.connect(self._send_chat)
        chat_layout.addWidget(self._chat_input, 1)
        chat_layout.addWidget(chat_send_btn)
        side_layout.addWidget(self._chat_container)

        main_row.addWidget(side_panel, 1)
        layout.addLayout(main_row, 1)

        return page

    # ------------------------------------------------------------------
    # Общие действия и настройки
    # ------------------------------------------------------------------
    def _load_settings(self) -> GameSettings:
        saved_url = str(self._settings.value("server_url", DEFAULT_SERVER_URL)).strip()
        if not _as_bool(self._settings.value("cloud_url_migrated", False), False):
            if not saved_url or saved_url in ("ws://localhost:8000/ws", "ws://127.0.0.1:8000/ws"):
                saved_url = DEFAULT_SERVER_URL
                self._settings.setValue("server_url", saved_url)
            self._settings.setValue("cloud_url_migrated", True)

        return GameSettings(
            music_enabled=_as_bool(self._settings.value("music_enabled", True), True),
            music_volume=max(0, min(100, _as_int(self._settings.value("music_volume", 45), 45))),
            sfx_enabled=_as_bool(self._settings.value("sfx_enabled", True), True),
            sfx_volume=max(0, min(100, _as_int(self._settings.value("sfx_volume", 80), 80))),
            animations_enabled=_as_bool(self._settings.value("animations_enabled", True), True),
            show_last_shot=_as_bool(self._settings.value("show_last_shot", True), True),
            default_ai_difficulty=str(
                self._settings.value("default_ai_difficulty", AIDifficulty.MEDIUM.value)
            ),
            player_name=str(self._settings.value("player_name", "Капитан")),
            server_url=saved_url or DEFAULT_SERVER_URL,
            menu_music_path=str(self._settings.value("menu_music_path", "")),
            battle_music_path=str(self._settings.value("battle_music_path", "")),
        )

    def _apply_settings(self, cfg: GameSettings, *, save: bool = True) -> None:
        self._game_settings = cfg
        self._sound.set_custom_music("menu", cfg.menu_music_path)
        self._sound.set_custom_music("battle", cfg.battle_music_path)
        self._sound.set_music_volume(cfg.music_volume / 100.0)
        self._sound.set_music_enabled(cfg.music_enabled)
        self._sound.set_sfx_volume(cfg.sfx_volume / 100.0)
        self._sound.set_sfx_enabled(cfg.sfx_enabled)

        self._music_btn.setText(
            "🎵 Музыка: Вкл" if cfg.music_enabled else "🎵 Музыка: Выкл"
        )
        self._sound_btn.setText(
            "🔊 Звук: Вкл" if cfg.sfx_enabled else "🔇 Звук: Выкл"
        )

        for board_w in (
            self._placement_board,
            self._own_battle_board,
            self._enemy_battle_board,
        ):
            board_w.set_animations_enabled(cfg.animations_enabled)
            board_w.set_show_last_shot(cfg.show_last_shot)

        diff_idx = self._ai_diff_combo.findData(
            AIDifficulty(cfg.default_ai_difficulty)
            if cfg.default_ai_difficulty in {d.value for d in AIDifficulty}
            else AIDifficulty.MEDIUM
        )
        if diff_idx >= 0:
            self._ai_diff_combo.setCurrentIndex(diff_idx)

        self._name_input.setText(cfg.player_name)
        if not self._host_local_chk.isChecked():
            self._server_url_input.setText(cfg.server_url)

        if save:
            self._settings.setValue("music_enabled", cfg.music_enabled)
            self._settings.setValue("music_volume", cfg.music_volume)
            self._settings.setValue("sfx_enabled", cfg.sfx_enabled)
            self._settings.setValue("sfx_volume", cfg.sfx_volume)
            self._settings.setValue("animations_enabled", cfg.animations_enabled)
            self._settings.setValue("show_last_shot", cfg.show_last_shot)
            self._settings.setValue("default_ai_difficulty", cfg.default_ai_difficulty)
            self._settings.setValue("player_name", cfg.player_name)
            self._settings.setValue("server_url", cfg.server_url)
            self._settings.setValue("menu_music_path", cfg.menu_music_path)
            self._settings.setValue("battle_music_path", cfg.battle_music_path)

    def _open_settings(self) -> None:
        self._sound.play("click")
        # Синхронизируем актуальные имя и URL из главного меню перед открытием
        current = GameSettings(
            music_enabled=self._sound.music_enabled,
            music_volume=round(self._sound.music_volume * 100),
            sfx_enabled=self._sound.sfx_enabled,
            sfx_volume=round(self._sound.sfx_volume * 100),
            animations_enabled=self._game_settings.animations_enabled,
            show_last_shot=self._game_settings.show_last_shot,
            default_ai_difficulty=AIDifficulty(self._ai_diff_combo.currentData()).value,
            player_name=self._name_input.text().strip() or self._game_settings.player_name,
            server_url=(
                self._game_settings.server_url
                if self._host_local_chk.isChecked()
                else (self._server_url_input.text().strip() or self._game_settings.server_url)
            ),
            menu_music_path=self._game_settings.menu_music_path,
            battle_music_path=self._game_settings.battle_music_path,
        )
        dlg = SettingsDialog(current, self._sound, parent=self)
        if dlg.exec():
            self._apply_settings(dlg.result_settings(), save=True)
            self._sound.play("click")

    def _toggle_music(self) -> None:
        new_val = not self._sound.music_enabled
        self._sound.set_music_enabled(new_val)
        self._game_settings.music_enabled = new_val
        self._settings.setValue("music_enabled", new_val)
        self._music_btn.setText("🎵 Музыка: Вкл" if new_val else "🎵 Музыка: Выкл")
        self._sound.play("click")

    def _toggle_sound(self) -> None:
        new_val = not self._sound.sfx_enabled
        self._sound.set_sfx_enabled(new_val)
        self._game_settings.sfx_enabled = new_val
        self._settings.setValue("sfx_enabled", new_val)
        self._sound_btn.setText("🔊 Звук: Вкл" if new_val else "🔇 Звук: Выкл")
        if new_val:
            self._sound.play("click")

    def _show_rules_dialog(self) -> None:
        self._sound.play("click")
        QMessageBox.information(
            self,
            "Правила игры «Морской бой»",
            "• Поле 10×10 (А–К, 1–10), флот из 10 кораблей: 1×4, 2×3, 3×2, 4×1.\n"
            "• Корабли не могут касаться друг друга даже углами.\n"
            "• При расстановке: ЛКМ — поставить/убрать корабль;\n"
            "  ПКМ, колёсико мыши, R или Пробел — повернуть.\n"
            "• В бою попадание («ранил»/«потопил») даёт дополнительный ход.\n"
            "• Клетки вокруг потопленного корабля открываются автоматически.\n"
            "• Для игры по сети используйте встроенный сервер (LAN / Radmin VPN)\n"
            "  или облачный адрес сервера (wss://.../ws).",
        )

    def _rotate_placement_if_active(self) -> None:
        if self._stack.currentIndex() == 2 and self._rotate_btn.isEnabled():
            self._placement_board.toggle_orientation()

    def _on_local_host_toggled(self, checked: bool) -> None:
        self._server_url_input.setEnabled(not checked)
        if checked:
            self._server_url_input.setText("ws://127.0.0.1:8000/ws")
        else:
            saved_url = str(self._settings.value("server_url", DEFAULT_SERVER_URL))
            self._server_url_input.setText(saved_url)

    def _return_to_menu(self) -> None:
        self._ai_timer.stop()
        self._pending_action = None
        self._network.disconnect()
        if self._using_local_host:
            self._local_server.stop()
            self._using_local_host = False
        self._game_mode = GameMode.NONE
        self._current_room_code = ""
        self._opponent_name = "Противник"
        self._header_mode_lbl.setText("Главное меню")
        self._stack.setCurrentIndex(0)
        self._sound.play_music("menu")

    def _reset_placement(self) -> None:
        self._player_board = Board()
        self._placement_board.set_board(self._player_board)
        self._placement_board.set_orientation(Orientation.HORIZONTAL)
        self._on_orientation_changed(Orientation.HORIZONTAL.value)
        self._placement_board.set_interactive(True)
        self._random_btn.setEnabled(True)
        self._clear_btn.setEnabled(True)
        self._rotate_btn.setEnabled(True)
        self._fleet_placement_panel.update_missing(self._player_board.missing_ship_sizes())
        self._ready_btn.setEnabled(False)

    # ------------------------------------------------------------------
    # Одиночная игра с ИИ
    # ------------------------------------------------------------------
    def _start_ai_mode(self) -> None:
        self._sound.play("click")
        self._game_mode = GameMode.AI
        difficulty = AIDifficulty(self._ai_diff_combo.currentData())
        self._ai_bot = BattleshipAI(difficulty=difficulty)
        self._opponent_name = f"ИИ ({difficulty.label_ru})"
        self._header_mode_lbl.setText(f"Одиночная игра — {self._opponent_name}")

        self._reset_placement()
        self._placement_status_lbl.setText(
            f"Расставьте корабли для боя против: {self._opponent_name}"
        )
        self._stack.setCurrentIndex(2)
        self._sound.play_music("menu")

    def _begin_ai_battle(self) -> None:
        self._ai_board = Board()
        self._ai_board.place_fleet_randomly()
        self._battle_finished = False
        self._your_turn = True
        self._player_shots = 0
        self._player_hits = 0
        self._enemy_shots = 0
        self._enemy_hits = 0

        self._own_battle_board.set_board(self._player_board)
        self._own_battle_board.set_last_shot(None)
        self._enemy_battle_board.reset_enemy_view()
        self._enemy_battle_board.set_interactive(True)

        self._enemy_title_lbl.setText(f"🎯 {self._opponent_name}")
        self._own_fleet_bar.set_counts(self._player_board.remaining_ship_counts())
        self._enemy_fleet_bar.set_counts(self._ai_board.remaining_ship_counts())

        self._rematch_btn.setText("🔁 Сыграть ещё")
        self._rematch_btn.setEnabled(True)
        self._rematch_btn.hide()
        self._chat_container.hide()
        self._battle_log.clear()
        self._append_log(f"Бой начался! Противник: {self._opponent_name}.")
        self._set_turn_badge(your_turn=True)
        self._stack.setCurrentIndex(3)
        self._sound.play_music("battle")

    def _ai_take_turn(self) -> None:
        if self._game_mode is not GameMode.AI or self._battle_finished or self._your_turn:
            return
        r, c = self._ai_bot.choose_shot_for_board(self._player_board)
        res = self._player_board.receive_shot(r, c)
        self._enemy_shots += 1
        if res.outcome is not ShotOutcome.MISS:
            self._enemy_hits += 1
        self._own_battle_board.set_last_shot((r, c))
        if res.outcome in (ShotOutcome.SUNK, ShotOutcome.WIN) and res.sunk_ship is not None:
            self._own_battle_board.trigger_effect(res.sunk_ship.cells, "sunk")
        else:
            self._own_battle_board.trigger_effect([(r, c)], res.outcome.value)
        self._own_fleet_bar.set_counts(self._player_board.remaining_ship_counts())

        coord_str = format_coord((r, c))
        if res.outcome is ShotOutcome.MISS:
            self._sound.play("miss")
            self._append_log(f"🤖 ИИ выстрелил в {coord_str}: Мимо.")
            self._your_turn = True
            self._enemy_battle_board.set_interactive(True)
            self._set_turn_badge(your_turn=True)
        elif res.outcome is ShotOutcome.HIT:
            self._sound.play("hit")
            self._append_log(f"🤖 ИИ выстрелил в {coord_str}: Попал!")
            self._ai_timer.start(520)
        elif res.outcome is ShotOutcome.SUNK:
            self._sound.play("sunk")
            self._append_log(f"🤖 ИИ выстрелил в {coord_str}: Потопил ваш корабль!")
            self._ai_timer.start(580)
        elif res.outcome is ShotOutcome.WIN:
            self._sound.play("lose")
            self._append_log(f"🤖 ИИ выстрелил в {coord_str}: Все ваши корабли потоплены!")
            self._finish_battle(you_won=False, enemy_ships=self._ai_board.export_ships())

    # ------------------------------------------------------------------
    # Расстановка кораблей
    # ------------------------------------------------------------------
    def _on_ship_placed(self, _length: int) -> None:
        self._sound.play("place")
        self._fleet_placement_panel.update_missing(self._player_board.missing_ship_sizes())
        self._ready_btn.setEnabled(self._player_board.is_fleet_complete())

    def _on_ship_removed(self, _length: int) -> None:
        self._sound.play("remove")
        self._fleet_placement_panel.update_missing(self._player_board.missing_ship_sizes())
        self._ready_btn.setEnabled(self._player_board.is_fleet_complete())

    def _on_orientation_changed(self, orientation_val: str) -> None:
        self._sound.play("rotate")
        label = "Горизонтально" if orientation_val == Orientation.HORIZONTAL.value else "Вертикально"
        self._rotate_btn.setText(f"🔄 Повернуть: {label} (R / ПКМ)")

    def _randomize_fleet(self) -> None:
        self._player_board.place_fleet_randomly()
        self._placement_board.update()
        all_cells = [cell for ship in self._player_board.ships for cell in ship.cells]
        self._placement_board.trigger_effect(all_cells, "place")
        self._sound.play("place")
        self._fleet_placement_panel.update_missing(self._player_board.missing_ship_sizes())
        self._ready_btn.setEnabled(True)

    def _clear_fleet(self) -> None:
        self._player_board.clear()
        self._placement_board.update()
        self._sound.play("remove")
        self._fleet_placement_panel.update_missing(self._player_board.missing_ship_sizes())
        self._ready_btn.setEnabled(False)

    def _confirm_placement(self) -> None:
        if not self._player_board.is_fleet_complete():
            return
        if self._game_mode is GameMode.AI:
            self._begin_ai_battle()
            return
        if self._game_mode is GameMode.ONLINE:
            self._placement_board.set_interactive(False)
            self._ready_btn.setEnabled(False)
            self._random_btn.setEnabled(False)
            self._clear_btn.setEnabled(False)
            self._rotate_btn.setEnabled(False)
            self._placement_status_lbl.setText(
                f"Вы готовы! Ожидаем готовность игрока {self._opponent_name}..."
            )
            self._network.send_json(
                {"type": "place_ships", "ships": self._player_board.export_ships()}
            )

    # ------------------------------------------------------------------
    # Онлайн-режим
    # ------------------------------------------------------------------
    def _connect_network_signals(self) -> None:
        self._network.connected.connect(self._on_ws_connected)
        self._network.status_changed.connect(self._on_ws_status)
        self._network.connection_error.connect(self._on_ws_error)
        self._network.disconnected.connect(self._on_ws_disconnected)
        self._network.message_received.connect(self._on_ws_message)

    def _save_online_prefs(self) -> tuple[str, str]:
        name = self._name_input.text().strip() or "Капитан"
        url = self._server_url_input.text().strip() or DEFAULT_SERVER_URL
        if not (url.startswith("ws://") or url.startswith("wss://")):
            url = "wss://" + url
            self._server_url_input.setText(url)
        self._settings.setValue("player_name", name)
        if not self._host_local_chk.isChecked():
            self._settings.setValue("server_url", url)
        return name, url

    def _create_online_room(self) -> None:
        name, url = self._save_online_prefs()
        self._game_mode = GameMode.ONLINE
        if self._host_local_chk.isChecked():
            try:
                self._local_server.start()
            except RuntimeError as exc:
                self._return_to_menu()
                QMessageBox.critical(self, "Локальный сервер", str(exc))
                return
            self._using_local_host = True
            url = "ws://127.0.0.1:8000/ws"
            ip = self._local_server.get_local_ip()
            self._lobby_ip_lbl.setText(
                f"Встроенный сервер запущен. Для игры по локальной сети/VPN адрес для друга:\nws://{ip}:8000/ws"
            )
            self._lobby_ip_lbl.show()
        else:
            self._lobby_ip_lbl.hide()

        self._pending_action = {"type": "create_room", "name": name}
        self._lobby_title_lbl.setText("Создание комнаты...")
        self._lobby_code_lbl.setText("....")
        self._copy_code_btn.setEnabled(False)
        self._lobby_status_lbl.setText("Подключение к серверу...")
        self._header_mode_lbl.setText("Онлайн-лобби")
        self._stack.setCurrentIndex(1)
        self._network.connect_to(url)

    def _join_online_room(self) -> None:
        code = self._room_code_input.text().strip().upper()
        if not code:
            QMessageBox.warning(self, "Код комнаты", "Введите код комнаты для подключения.")
            return
        name, url = self._save_online_prefs()
        self._game_mode = GameMode.ONLINE
        self._lobby_ip_lbl.hide()
        self._pending_action = {"type": "join_room", "code": code, "name": name}
        self._lobby_title_lbl.setText(f"Вход в комнату {code}...")
        self._lobby_code_lbl.setText(code)
        self._copy_code_btn.setEnabled(False)
        self._lobby_status_lbl.setText("Подключение к серверу...")
        self._header_mode_lbl.setText("Онлайн-лобби")
        self._stack.setCurrentIndex(1)
        self._network.connect_to(url)

    def _copy_room_code(self) -> None:
        if self._current_room_code:
            QApplication.clipboard().setText(self._current_room_code)
            self._lobby_status_lbl.setText(
                f"Код {self._current_room_code} скопирован в буфер обмена!"
            )

    def _on_ws_connected(self) -> None:
        if self._pending_action is not None:
            action = self._pending_action
            self._pending_action = None
            self._network.send_json(action)

    def _on_ws_status(self, text: str) -> None:
        if self._stack.currentIndex() == 1:
            self._lobby_status_lbl.setText(text)

    def _on_ws_error(self, message: str) -> None:
        if self._game_mode is not GameMode.ONLINE:
            return
        self._return_to_menu()
        QMessageBox.critical(self, "Ошибка сети", message)

    def _on_ws_disconnected(self, message: str) -> None:
        if self._game_mode is not GameMode.ONLINE:
            return
        self._return_to_menu()
        QMessageBox.information(self, "Соединение закрыто", message)

    def _on_ws_message(self, data: dict[str, Any]) -> None:
        msg_type = data.get("type")

        if msg_type == "error":
            err_msg = str(data.get("message", "Ошибка"))
            if self._stack.currentIndex() == 1:
                self._return_to_menu()
            elif (
                self._stack.currentIndex() == 3
                and self._your_turn
                and not self._battle_finished
            ):
                self._enemy_battle_board.set_interactive(True)
            QMessageBox.warning(self, "Сервер", err_msg)
            return

        if msg_type == "room_created":
            self._current_room_code = str(data.get("code", ""))
            self._lobby_title_lbl.setText("Комната создана! Код для друга:")
            self._lobby_code_lbl.setText(self._current_room_code)
            self._copy_code_btn.setEnabled(True)
            self._lobby_status_lbl.setText("Ожидаем, пока друг введёт этот код...")
            return

        if msg_type == "room_joined":
            self._current_room_code = str(data.get("code", ""))
            self._opponent_name = str(data.get("opponent_name", "Противник"))
            return

        if msg_type == "opponent_joined":
            self._opponent_name = str(data.get("opponent_name", "Противник"))
            return

        if msg_type == "phase_placing":
            self._header_mode_lbl.setText(
                f"Онлайн ({self._current_room_code}) — против {self._opponent_name}"
            )
            self._reset_placement()
            self._placement_status_lbl.setText(
                f"Соперник {self._opponent_name} подключился! Расставьте корабли."
            )
            self._stack.setCurrentIndex(2)
            return

        if msg_type == "opponent_ready":
            if self._stack.currentIndex() == 2:
                self._placement_status_lbl.setText(
                    f"{self._opponent_name} уже расставил флот и ждёт вас!"
                )
            return

        if msg_type == "game_started":
            self._battle_finished = False
            self._your_turn = bool(data.get("your_turn", False))
            self._player_shots = 0
            self._player_hits = 0
            self._enemy_shots = 0
            self._enemy_hits = 0
            self._own_battle_board.set_board(self._player_board)
            self._own_battle_board.set_last_shot(None)
            self._enemy_battle_board.reset_enemy_view()
            self._enemy_battle_board.set_interactive(self._your_turn)

            self._enemy_title_lbl.setText(f"🎯 Поле: {self._opponent_name}")
            self._own_fleet_bar.set_counts(self._player_board.remaining_ship_counts())
            self._enemy_fleet_bar.set_counts({4: 1, 3: 2, 2: 3, 1: 4})

            self._rematch_btn.setText("🔁 Реванш")
            self._rematch_btn.setEnabled(True)
            self._rematch_btn.hide()
            self._chat_container.show()
            self._battle_log.clear()
            self._append_log(f"Онлайн-бой против {self._opponent_name} начался!")
            self._set_turn_badge(self._your_turn)
            self._stack.setCurrentIndex(3)
            self._sound.play_music("battle")
            if self._your_turn:
                self._sound.play("turn")
            return

        if msg_type == "shot_result":
            self._handle_online_shot_result(data)
            return

        if msg_type == "game_over":
            you_won = bool(data.get("you_won", False))
            enemy_ships = data.get("enemy_ships", [])
            self._sound.play("win" if you_won else "lose")
            self._finish_battle(you_won=you_won, enemy_ships=enemy_ships)
            return

        if msg_type == "rematch_requested":
            by_you = bool(data.get("by_you", False))
            if by_you:
                self._append_log("Вы предложили реванш. Ждём ответа друга...")
            else:
                self._append_log(f"{self._opponent_name} предлагает реванш!")
                self._rematch_btn.setText("🔁 Принять реванш!")
            return

        if msg_type == "rematch_started":
            self._reset_placement()
            self._placement_status_lbl.setText(
                f"Реванш против {self._opponent_name}! Новая расстановка кораблей."
            )
            self._stack.setCurrentIndex(2)
            self._sound.play_music("menu")
            return

        if msg_type == "chat":
            sender = str(data.get("sender", ""))
            text = str(data.get("text", ""))
            by_you = bool(data.get("by_you"))
            prefix = "Вы" if by_you else sender
            self._append_log(f"💬 {prefix}: {text}")
            if not by_you:
                self._sound.play("chat")
            return

        if msg_type == "opponent_disconnected":
            opp_name = self._opponent_name
            self._return_to_menu()
            QMessageBox.information(
                self,
                "Противник вышел",
                f"Игрок {opp_name} отключился от комнаты.",
            )

    # ------------------------------------------------------------------
    # Выстрелы и финал боя
    # ------------------------------------------------------------------
    def _on_player_fired(self, row: int, col: int) -> None:
        if self._battle_finished or not self._your_turn:
            return

        if self._game_mode is GameMode.AI:
            res = self._ai_board.receive_shot(row, col)
            self._player_shots += 1
            if res.outcome is not ShotOutcome.MISS:
                self._player_hits += 1
            self._enemy_battle_board.apply_enemy_shot(
                row,
                col,
                res.outcome.value,
                res.auto_misses,
                res.sunk_ship.to_dict() if res.sunk_ship else None,
            )
            self._enemy_fleet_bar.set_counts(self._ai_board.remaining_ship_counts())

            coord_str = format_coord((row, col))
            if res.outcome is ShotOutcome.MISS:
                self._sound.play("miss")
                self._append_log(f"🎯 Вы -> {coord_str}: Мимо.")
                self._your_turn = False
                self._enemy_battle_board.set_interactive(False)
                self._set_turn_badge(your_turn=False)
                self._ai_timer.start(450)
            elif res.outcome is ShotOutcome.HIT:
                self._sound.play("hit")
                self._append_log(f"🔥 Вы -> {coord_str}: Попадание!")
            elif res.outcome is ShotOutcome.SUNK:
                self._sound.play("sunk")
                self._append_log(f"💥 Вы -> {coord_str}: Корабль потоплен!")
            elif res.outcome is ShotOutcome.WIN:
                self._sound.play("win")
                self._append_log(f"🏆 Вы -> {coord_str}: Победа! Весь флот врага уничтожен!")
                self._finish_battle(you_won=True, enemy_ships=self._ai_board.export_ships())
            return

        if self._game_mode is GameMode.ONLINE:
            self._sound.play("fire")
            self._enemy_battle_board.set_interactive(False)
            self._network.send_json({"type": "fire", "row": row, "col": col})

    def _handle_online_shot_result(self, data: dict[str, Any]) -> None:
        row = int(data["row"])
        col = int(data["col"])
        outcome = str(data["outcome"])
        you_shot = bool(data["you_shot"])
        auto_misses = data.get("auto_misses", [])
        sunk_ship = data.get("sunk_ship")
        next_turn = bool(data.get("next_turn_is_yours", False))

        self._own_fleet_bar.set_counts(data.get("your_remaining", {}))
        self._enemy_fleet_bar.set_counts(data.get("enemy_remaining", {}))

        coord_str = format_coord((row, col))
        outcome_labels = {
            "miss": "Мимо",
            "hit": "Попадание!",
            "sunk": "Потоплен!",
            "win": "Потоплен последний корабль!",
        }
        label = outcome_labels.get(outcome, outcome)

        if you_shot:
            self._player_shots += 1
            if outcome != "miss":
                self._player_hits += 1
            self._enemy_battle_board.apply_enemy_shot(
                row, col, outcome, auto_misses, sunk_ship
            )
            self._append_log(f"🎯 Вы -> {coord_str}: {label}")
        else:
            self._enemy_shots += 1
            if outcome != "miss":
                self._enemy_hits += 1
            res = self._player_board.receive_shot(row, col)
            self._own_battle_board.set_last_shot((row, col))
            if res.outcome in (ShotOutcome.SUNK, ShotOutcome.WIN) and res.sunk_ship is not None:
                self._own_battle_board.trigger_effect(res.sunk_ship.cells, "sunk")
            else:
                self._own_battle_board.trigger_effect([(row, col)], res.outcome.value)
            self._append_log(f"💢 {self._opponent_name} -> {coord_str}: {label}")

        if outcome in ("miss", "hit", "sunk"):
            self._sound.play(outcome)

        if outcome != "win":
            was_your_turn = self._your_turn
            self._your_turn = next_turn
            self._enemy_battle_board.set_interactive(next_turn)
            self._set_turn_badge(next_turn)
            if not was_your_turn and next_turn:
                self._sound.play("turn")

    def _finish_battle(self, you_won: bool, enemy_ships: list[dict[str, Any]]) -> None:
        self._battle_finished = True
        self._your_turn = False
        self._ai_timer.stop()
        self._sound.stop_music()
        self._enemy_battle_board.set_interactive(False)
        if enemy_ships:
            self._enemy_battle_board.reveal_ships(enemy_ships)

        acc = (
            round(self._player_hits * 100 / self._player_shots)
            if self._player_shots > 0
            else 0
        )
        own_alive = sum(self._player_board.remaining_ship_counts().values())
        self._append_log(
            f"📊 Итоги: ваши выстрелы {self._player_shots}, попаданий {self._player_hits} ({acc}%), "
            f"уцелело кораблей: {own_alive}/10."
        )

        if you_won:
            self._turn_badge.setText(
                f"🏆 ПОБЕДА! Вы потопили весь флот противника! (Точность: {acc}%)"
            )
            self._turn_badge.setStyleSheet(
                "font-size: 16px; font-weight: 800; padding: 8px 16px; border-radius: 10px;"
                "background-color: #14532D; color: #86EFAC; border: 1px solid #22C55E;"
            )
        else:
            self._turn_badge.setText(
                f"💀 ПОРАЖЕНИЕ! Победил {self._opponent_name}. (Ваша точность: {acc}%)"
            )
            self._turn_badge.setStyleSheet(
                "font-size: 16px; font-weight: 800; padding: 8px 16px; border-radius: 10px;"
                "background-color: #7F1D1D; color: #FCA5A5; border: 1px solid #EF4444;"
            )
        self._rematch_btn.show()

    def _request_rematch(self) -> None:
        self._sound.play("click")
        if self._game_mode is GameMode.AI:
            self._reset_placement()
            self._placement_status_lbl.setText(
                f"Новая партия против: {self._opponent_name}. Расставьте корабли!"
            )
            self._stack.setCurrentIndex(2)
            self._sound.play_music("menu")
            return
        if self._game_mode is GameMode.ONLINE:
            self._rematch_btn.setEnabled(False)
            self._network.send_json({"type": "rematch"})

    def _send_chat(self) -> None:
        if self._game_mode is not GameMode.ONLINE:
            return
        text = self._chat_input.text().strip()
        if not text:
            return
        self._chat_input.clear()
        self._network.send_json({"type": "chat", "text": text})

    def _set_turn_badge(self, your_turn: bool) -> None:
        if your_turn:
            self._turn_badge.setText("🎯 Ваш ход — выберите клетку на поле противника!")
            self._turn_badge.setStyleSheet(
                "font-size: 15px; font-weight: 700; padding: 8px 16px; border-radius: 10px;"
                "background-color: #0C4A6E; color: #7DD3FC; border: 1px solid #38BDF8;"
            )
        else:
            self._turn_badge.setText(f"⏳ Ход противника ({self._opponent_name})...")
            self._turn_badge.setStyleSheet(
                "font-size: 15px; font-weight: 700; padding: 8px 16px; border-radius: 10px;"
                "background-color: #431407; color: #FDBA74; border: 1px solid #F97316;"
            )

    def _append_log(self, text: str) -> None:
        self._battle_log.append(text)

    def closeEvent(self, event) -> None:  # type: ignore[override]
        self._ai_timer.stop()
        self._sound.shutdown()
        self._network.disconnect()
        if self._using_local_host:
            self._local_server.stop()
        super().closeEvent(event)
