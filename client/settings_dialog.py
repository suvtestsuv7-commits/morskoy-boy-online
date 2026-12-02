"""Диалог настроек игры: музыка, звуковые эффекты, анимации и онлайн-профиль."""

from __future__ import annotations

from dataclasses import dataclass

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from ai import AIDifficulty

from .sound import SoundManager

DEFAULT_SERVER_URL = "wss://battleship-online-server-jrwt.onrender.com/ws"


@dataclass
class GameSettings:
    """Текущие пользовательские настройки приложения."""

    music_enabled: bool = True
    music_volume: int = 45
    sfx_enabled: bool = True
    sfx_volume: int = 80
    animations_enabled: bool = True
    show_last_shot: bool = True
    default_ai_difficulty: str = AIDifficulty.MEDIUM.value
    player_name: str = "Капитан"
    server_url: str = DEFAULT_SERVER_URL
    host_local_server: bool = False
    menu_music_path: str = ""
    battle_music_path: str = ""


class SettingsDialog(QDialog):
    """Модальное окно настроек с предпрослушиванием громкости."""

    def __init__(
        self,
        current: GameSettings,
        sound: SoundManager,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Настройки — Морской бой")
        self.setModal(True)
        self.setMinimumWidth(480)

        self._sound = sound
        self._orig = current

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(14)

        title = QLabel("⚙ Настройки игры")
        title.setObjectName("SectionTitle")
        layout.addWidget(title)

        # Блок 1: Аудио
        audio_card = QFrame()
        audio_card.setObjectName("Card")
        audio_layout = QVBoxLayout(audio_card)
        audio_layout.setContentsMargins(16, 14, 16, 14)
        audio_layout.setSpacing(10)

        audio_hdr = QLabel("Аудио и музыка")
        audio_hdr.setStyleSheet("font-weight: 700; color: #38BDF8; background: transparent;")
        audio_layout.addWidget(audio_hdr)

        self._music_chk = QCheckBox("Фоновая музыка (меню и бой)")
        self._music_chk.setChecked(current.music_enabled)
        self._music_chk.toggled.connect(self._on_audio_preview_changed)
        audio_layout.addWidget(self._music_chk)

        music_row = QHBoxLayout()
        m_lbl = QLabel("Громкость музыки:")
        m_lbl.setStyleSheet("background: transparent;")
        self._music_slider = QSlider(Qt.Orientation.Horizontal)
        self._music_slider.setRange(0, 100)
        self._music_slider.setValue(current.music_volume)
        self._music_slider.valueChanged.connect(self._on_audio_preview_changed)
        self._music_val_lbl = QLabel(f"{current.music_volume}%")
        self._music_val_lbl.setFixedWidth(40)
        self._music_val_lbl.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self._music_val_lbl.setStyleSheet("color: #94A3B8; background: transparent;")
        music_row.addWidget(m_lbl)
        music_row.addWidget(self._music_slider, 1)
        music_row.addWidget(self._music_val_lbl)
        audio_layout.addLayout(music_row)

        self._sfx_chk = QCheckBox("Звуковые эффекты (выстрелы, взрывы, всплески)")
        self._sfx_chk.setChecked(current.sfx_enabled)
        self._sfx_chk.toggled.connect(self._on_audio_preview_changed)
        audio_layout.addWidget(self._sfx_chk)

        sfx_row = QHBoxLayout()
        s_lbl = QLabel("Громкость эффектов:")
        s_lbl.setStyleSheet("background: transparent;")
        self._sfx_slider = QSlider(Qt.Orientation.Horizontal)
        self._sfx_slider.setRange(0, 100)
        self._sfx_slider.setValue(current.sfx_volume)
        self._sfx_slider.valueChanged.connect(self._on_audio_preview_changed)
        self._sfx_val_lbl = QLabel(f"{current.sfx_volume}%")
        self._sfx_val_lbl.setFixedWidth(40)
        self._sfx_val_lbl.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self._sfx_val_lbl.setStyleSheet("color: #94A3B8; background: transparent;")
        test_sfx_btn = QPushButton("🔊 Тест")
        test_sfx_btn.clicked.connect(self._test_sfx)
        sfx_row.addWidget(s_lbl)
        sfx_row.addWidget(self._sfx_slider, 1)
        sfx_row.addWidget(self._sfx_val_lbl)
        sfx_row.addWidget(test_sfx_btn)
        audio_layout.addLayout(sfx_row)

        self._menu_music_edit = self._add_music_picker_row(
            audio_layout, "Музыка меню:", current.menu_music_path
        )
        self._battle_music_edit = self._add_music_picker_row(
            audio_layout, "Музыка боя:", current.battle_music_path
        )

        layout.addWidget(audio_card)

        # Блок 2: Игровой процесс
        game_card = QFrame()
        game_card.setObjectName("Card")
        game_layout = QVBoxLayout(game_card)
        game_layout.setContentsMargins(16, 14, 16, 14)
        game_layout.setSpacing(10)

        game_hdr = QLabel("Игровой процесс и визуал")
        game_hdr.setStyleSheet("font-weight: 700; color: #38BDF8; background: transparent;")
        game_layout.addWidget(game_hdr)

        self._anim_chk = QCheckBox("Анимации выстрелов, всплесков и постановки кораблей")
        self._anim_chk.setChecked(current.animations_enabled)
        game_layout.addWidget(self._anim_chk)

        self._last_shot_chk = QCheckBox("Подсвечивать клетку последнего выстрела")
        self._last_shot_chk.setChecked(current.show_last_shot)
        game_layout.addWidget(self._last_shot_chk)

        diff_row = QHBoxLayout()
        diff_lbl = QLabel("Сложность ИИ по умолчанию:")
        diff_lbl.setStyleSheet("background: transparent;")
        self._diff_combo = QComboBox()
        self._diff_combo.addItem("Лёгкий", AIDifficulty.EASY.value)
        self._diff_combo.addItem("Средний", AIDifficulty.MEDIUM.value)
        self._diff_combo.addItem("Сложный", AIDifficulty.HARD.value)
        idx = self._diff_combo.findData(current.default_ai_difficulty)
        self._diff_combo.setCurrentIndex(max(0, idx))
        diff_row.addWidget(diff_lbl)
        diff_row.addWidget(self._diff_combo, 1)
        game_layout.addLayout(diff_row)

        layout.addWidget(game_card)

        # Блок 3: Профиль и сервер
        net_card = QFrame()
        net_card.setObjectName("Card")
        net_layout = QVBoxLayout(net_card)
        net_layout.setContentsMargins(16, 14, 16, 14)
        net_layout.setSpacing(10)

        net_hdr = QLabel("Профиль и онлайн-сервер")
        net_hdr.setStyleSheet("font-weight: 700; color: #38BDF8; background: transparent;")
        net_layout.addWidget(net_hdr)

        name_row = QHBoxLayout()
        n_lbl = QLabel("Имя капитана:")
        n_lbl.setStyleSheet("background: transparent;")
        self._name_edit = QLineEdit(current.player_name)
        self._name_edit.setMaxLength(20)
        name_row.addWidget(n_lbl)
        name_row.addWidget(self._name_edit, 1)
        net_layout.addLayout(name_row)

        srv_row = QHBoxLayout()
        srv_lbl = QLabel("Адрес сервера:")
        srv_lbl.setStyleSheet("background: transparent;")
        self._server_edit = QLineEdit(current.server_url)
        self._server_edit.setPlaceholderText(DEFAULT_SERVER_URL)
        self._server_edit.setEnabled(not current.host_local_server)
        reset_srv_btn = QPushButton("Облако")
        reset_srv_btn.setToolTip("Вернуть облачный сервер по умолчанию")
        reset_srv_btn.clicked.connect(self._reset_to_cloud_server)
        srv_row.addWidget(srv_lbl)
        srv_row.addWidget(self._server_edit, 1)
        srv_row.addWidget(reset_srv_btn)
        net_layout.addLayout(srv_row)

        self._local_host_chk = QCheckBox(
            "Запускать встроенный сервер на этом ПК (только для LAN / Radmin VPN)"
        )
        self._local_host_chk.setChecked(current.host_local_server)
        self._local_host_chk.toggled.connect(
            lambda checked: self._server_edit.setEnabled(not checked)
        )
        net_layout.addWidget(self._local_host_chk)

        layout.addWidget(net_card)

        # Кнопки сохранения / отмены
        btn_row = QHBoxLayout()
        btn_row.addStretch()
        cancel_btn = QPushButton("Отмена")
        cancel_btn.clicked.connect(self.reject)
        save_btn = QPushButton("Сохранить")
        save_btn.setObjectName("SuccessBtn")
        save_btn.setMinimumWidth(130)
        save_btn.clicked.connect(self.accept)
        btn_row.addWidget(cancel_btn)
        btn_row.addWidget(save_btn)
        layout.addLayout(btn_row)

    def _add_music_picker_row(
        self, parent_layout: QVBoxLayout, label_text: str, initial_path: str
    ) -> QLineEdit:
        row = QHBoxLayout()
        lbl = QLabel(label_text)
        lbl.setStyleSheet("background: transparent;")
        edit = QLineEdit(initial_path)
        edit.setPlaceholderText("Встроенная (или выберите MP3/WAV/OGG)")
        browse_btn = QPushButton("Обзор...")
        browse_btn.clicked.connect(lambda: self._browse_music(edit))
        clear_btn = QPushButton("✕")
        clear_btn.setToolTip("Вернуть встроенную музыку")
        clear_btn.clicked.connect(lambda: edit.setText(""))
        row.addWidget(lbl)
        row.addWidget(edit, 1)
        row.addWidget(browse_btn)
        row.addWidget(clear_btn)
        parent_layout.addLayout(row)
        return edit

    def _reset_to_cloud_server(self) -> None:
        self._local_host_chk.setChecked(False)
        self._server_edit.setText(DEFAULT_SERVER_URL)

    def _browse_music(self, target_edit: QLineEdit) -> None:
        file_path, _ = QFileDialog.getOpenFileName(
            self,
            "Выбрать аудиофайл",
            "",
            "Аудиофайлы (*.mp3 *.wav *.ogg *.flac *.m4a);;Все файлы (*.*)",
        )
        if file_path:
            target_edit.setText(file_path)

    def _on_audio_preview_changed(self) -> None:
        m_vol = self._music_slider.value()
        s_vol = self._sfx_slider.value()
        self._music_val_lbl.setText(f"{m_vol}%")
        self._sfx_val_lbl.setText(f"{s_vol}%")

        self._sound.set_music_volume(m_vol / 100.0)
        self._sound.set_music_enabled(self._music_chk.isChecked())
        self._sound.set_sfx_volume(s_vol / 100.0)
        self._sound.set_sfx_enabled(self._sfx_chk.isChecked())

    def _test_sfx(self) -> None:
        self._on_audio_preview_changed()
        self._sound.play("hit")

    def reject(self) -> None:
        # Возвращаем прежние аудиопараметры при отмене
        self._sound.set_music_volume(self._orig.music_volume / 100.0)
        self._sound.set_music_enabled(self._orig.music_enabled)
        self._sound.set_sfx_volume(self._orig.sfx_volume / 100.0)
        self._sound.set_sfx_enabled(self._orig.sfx_enabled)
        super().reject()

    def result_settings(self) -> GameSettings:
        url = self._server_edit.text().strip() or DEFAULT_SERVER_URL
        if not (url.startswith("ws://") or url.startswith("wss://")):
            url = "wss://" + url
        name = self._name_edit.text().strip() or "Капитан"
        return GameSettings(
            music_enabled=self._music_chk.isChecked(),
            music_volume=self._music_slider.value(),
            sfx_enabled=self._sfx_chk.isChecked(),
            sfx_volume=self._sfx_slider.value(),
            animations_enabled=self._anim_chk.isChecked(),
            show_last_shot=self._last_shot_chk.isChecked(),
            default_ai_difficulty=str(self._diff_combo.currentData()),
            player_name=name,
            server_url=url,
            host_local_server=self._local_host_chk.isChecked(),
            menu_music_path=self._menu_music_edit.text().strip(),
            battle_music_path=self._battle_music_edit.text().strip(),
        )
