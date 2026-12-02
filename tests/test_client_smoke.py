"""Smoke- и UI-тесты графического интерфейса PySide6 и сетевого хоста."""

from __future__ import annotations

import os
import random
import socket
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QMouseEvent
from PySide6.QtWidgets import QApplication

from client.main_window import GameMode, MainWindow
from client.network import LocalServerHost, NetworkClient
from client.settings_dialog import GameSettings, SettingsDialog
from client.sound import SoundManager
from client.widgets.board_widget import BoardMode, BoardWidget
from core import Board, CellState, Orientation


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def test_mainwindow_ai_flow_smoke():
    app = QApplication.instance() or QApplication([])
    win = MainWindow()

    # Запуск режима ИИ
    win._start_ai_mode()
    assert win._game_mode is GameMode.AI
    assert win._stack.currentIndex() == 2

    # Поворот и случайная расстановка
    assert win._placement_board._orientation is Orientation.HORIZONTAL
    win._rotate_placement_if_active()
    assert win._placement_board._orientation is Orientation.VERTICAL

    win._randomize_fleet()
    assert win._player_board.is_fleet_complete()
    assert win._ready_btn.isEnabled()

    win._confirm_placement()
    assert win._stack.currentIndex() == 3

    # Проигрываем быструю партию до финала и проверяем статистику + реванш
    for r in range(10):
        for c in range(10):
            if win._battle_finished:
                break
            if win._enemy_battle_board._public_grid[r][c] is CellState.EMPTY:
                win._your_turn = True
                win._on_player_fired(r, c)
    assert win._battle_finished
    assert win._sound.current_track is None
    assert not win._rematch_btn.isHidden()

    win._request_rematch()
    assert win._stack.currentIndex() == 2
    assert win._sound.current_track == "menu"
    assert not win._player_board.is_fleet_complete()

    win._return_to_menu()
    assert win._stack.currentIndex() == 0
    win.close()
    app.processEvents()


def test_board_widget_painting_and_interaction():
    app = QApplication.instance() or QApplication([])

    # PLACEMENT: ставим и снимаем корабль, проверяем отрисовку с анимациями
    board = Board()
    w_place = BoardWidget(BoardMode.PLACEMENT, cell_size=32)
    w_place.set_board(board)
    w_place.set_selected_length(2)

    pos = QPointF(w_place._header_size + 10, w_place._header_size + 10)
    press_left = QMouseEvent(
        QMouseEvent.Type.MouseButtonPress,
        pos,
        pos,
        Qt.MouseButton.LeftButton,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    w_place.mousePressEvent(press_left)
    assert len(board.ships) == 1

    # Правый клик поворачивает
    press_right = QMouseEvent(
        QMouseEvent.Type.MouseButtonPress,
        pos,
        pos,
        Qt.MouseButton.RightButton,
        Qt.MouseButton.RightButton,
        Qt.KeyboardModifier.NoModifier,
    )
    w_place.mousePressEvent(press_right)
    assert w_place._orientation is Orientation.VERTICAL

    w_place._hover_cell = (0, 0)
    w_place.grab()
    w_place._step_animations()

    # Повторный ЛКМ по кораблю снимает его
    w_place.mousePressEvent(press_left)
    assert len(board.ships) == 0

    # ENEMY_BATTLE: попадание, потопление, раскрытие и рендер
    enemy = Board()
    enemy.place_fleet_randomly(rng=random.Random(5))
    w_enemy = BoardWidget(BoardMode.ENEMY_BATTLE, cell_size=32)
    ship0 = enemy.ships[0]
    w_enemy.apply_enemy_shot(0, 9, "miss", [])
    w_enemy.apply_enemy_shot(
        ship0.cells[0][0],
        ship0.cells[0][1],
        "sunk",
        ship0.surrounding_cells(),
        ship0.to_dict(),
    )
    w_enemy.reveal_ships(enemy.export_ships())
    w_enemy._hover_cell = (5, 5)
    w_enemy.grab()
    w_enemy._step_animations()
    app.processEvents()


def test_local_server_and_network_client_roundtrip():
    app = QApplication.instance() or QApplication([])
    port = _free_port()
    host = LocalServerHost(port=port)
    host.start()
    assert host.is_running

    client = NetworkClient()
    events: list[dict] = []
    connected_flag = [False]
    errors: list[str] = []

    client.connected.connect(lambda: connected_flag.__setitem__(0, True))
    client.message_received.connect(events.append)
    client.connection_error.connect(errors.append)

    try:
        client.connect_to(f"ws://127.0.0.1:{port}/ws")
        deadline = time.monotonic() + 4.0
        while not connected_flag[0] and time.monotonic() < deadline:
            app.processEvents()
            time.sleep(0.02)
        assert connected_flag[0], f"Не удалось подключиться: {errors}"

        client.send_json({"type": "create_room", "name": "Тест"})
        deadline = time.monotonic() + 3.0
        while not events and time.monotonic() < deadline:
            app.processEvents()
            time.sleep(0.02)
        assert events and events[0]["type"] == "room_created"
    finally:
        client.disconnect()
        host.stop()
        assert not host.is_running
        app.processEvents()


def test_network_client_cancel_while_connecting_no_spurious_signals():
    app = QApplication.instance() or QApplication([])
    client = NetworkClient()
    errors: list[str] = []
    disconnected: list[str] = []
    client.connection_error.connect(errors.append)
    client.disconnected.connect(disconnected.append)

    unused_port = _free_port()
    client.connect_to(f"ws://127.0.0.1:{unused_port}/ws")
    client.disconnect()
    for _ in range(10):
        app.processEvents()
        time.sleep(0.02)

    assert errors == []
    assert disconnected == []


def test_two_mainwindows_online_match_smoke():
    app = QApplication.instance() or QApplication([])
    port = _free_port()
    host = LocalServerHost(port=port)
    host.start()

    w1 = MainWindow()
    w2 = MainWindow()
    w1._sound.enabled = False
    w2._sound.enabled = False
    url = f"ws://127.0.0.1:{port}/ws"

    def pump(condition, timeout: float = 4.0) -> None:
        deadline = time.monotonic() + timeout
        while not condition() and time.monotonic() < deadline:
            app.processEvents()
            time.sleep(0.02)
        assert condition(), "Таймаут ожидания сетевого события в GUI"

    try:
        # w1 создаёт лобби
        w1._game_settings.server_url = url
        w1._game_settings.host_local_server = False
        w1._create_online_room()
        pump(lambda: bool(w1._current_room_code))
        code = w1._current_room_code
        assert len(code) == 4

        # w2 вводит код в нижнем регистре -> автоперевод в верхний регистр и вход
        w2._game_settings.server_url = url
        w2._game_settings.host_local_server = False
        w2._uppercase_room_code(code.lower())
        w2._room_code_input.setText(code.lower())
        w2._uppercase_room_code(w2._room_code_input.text())
        assert w2._room_code_input.text() == code
        w2._join_online_room()
        pump(lambda: w1._stack.currentIndex() == 2 and w2._stack.currentIndex() == 2)

        # Оба расставляют корабли и подтверждают готовность
        w1._randomize_fleet()
        w2._randomize_fleet()
        w1._confirm_placement()
        w2._confirm_placement()
        pump(lambda: w1._stack.currentIndex() == 3 and w2._stack.currentIndex() == 3)

        # Чат и выстрел первого игрока
        w1._chat_input.setText("Удачи!")
        w1._send_chat()
        pump(lambda: "Удачи!" in w2._battle_log.toPlainText())

        assert w1._your_turn is True
        assert w2._your_turn is False
        w1._on_player_fired(0, 0)
        pump(lambda: "А1" in w1._battle_log.toPlainText() and "А1" in w2._battle_log.toPlainText())
    finally:
        w1._return_to_menu()
        w2._return_to_menu()
        w1.close()
        w2.close()
        host.stop()
        app.processEvents()


def test_sound_manager_music_and_sfx():
    app = QApplication.instance() or QApplication([])
    sm = SoundManager(enabled=True, sfx_volume=0.6, music_enabled=True, music_volume=0.4)
    try:
        assert set(sm._music_paths.keys()) == {"menu", "battle"}
        for name, path in {**sm._sfx_paths, **sm._music_paths}.items():
            assert path.exists(), f"Отсутствует WAV-файл для {name}"
            assert path.read_bytes()[:4] == b"RIFF", f"Неверный WAV-заголовок у {name}"

        assert len(sm._sfx_paths) >= 12

        sm.play_music("menu")
        assert sm.current_track == "menu"
        sm.play_music("battle")
        assert sm.current_track == "battle"
        sm.set_music_volume(1.5)
        assert sm.music_volume == 1.0
        sm.set_sfx_volume(-0.2)
        assert sm.sfx_volume == 0.0
        sm.set_sfx_enabled(False)
        assert not sm.sfx_enabled
        sm.play("hit")
        sm.stop_music()
        assert sm.current_track is None

        # Встроенные MP3-треки должны подхватываться по умолчанию
        menu_resolved = sm._resolve_music_path("menu")
        battle_resolved = sm._resolve_music_path("battle")
        assert menu_resolved is not None and menu_resolved.name == "menu.mp3"
        assert battle_resolved is not None and battle_resolved.name == "battle.mp3"

        # Пользовательский файл музыки временно перекрывает встроенный и сбрасывается обратно
        custom_wav = sm._music_paths["menu"]
        sm.set_custom_music("battle", str(custom_wav))
        assert sm._resolve_music_path("battle") == custom_wav
        sm.set_custom_music("battle", "")
        assert sm._resolve_music_path("battle") == battle_resolved
    finally:
        sm.shutdown()
        app.processEvents()


def test_settings_dialog_apply_and_cancel():
    app = QApplication.instance() or QApplication([])
    win = MainWindow()
    orig_music_vol = round(win._sound.music_volume * 100)
    orig_sfx_vol = round(win._sound.sfx_volume * 100)

    try:
        # Проверка отмены: изменения слайдеров должны откатиться
        cur = GameSettings(
            music_enabled=True,
            music_volume=orig_music_vol,
            sfx_enabled=True,
            sfx_volume=orig_sfx_vol,
        )
        dlg_cancel = SettingsDialog(cur, win._sound, parent=win)
        dlg_cancel._music_slider.setValue(10)
        dlg_cancel._sfx_slider.setValue(20)
        dlg_cancel.reject()
        assert round(win._sound.music_volume * 100) == orig_music_vol
        assert round(win._sound.sfx_volume * 100) == orig_sfx_vol

        # Проверка применения настроек
        new_cfg = GameSettings(
            music_enabled=False,
            music_volume=35,
            sfx_enabled=True,
            sfx_volume=75,
            animations_enabled=False,
            show_last_shot=False,
            default_ai_difficulty="hard",
            player_name="Адмирал",
            server_url="example.com/ws",
        )
        dlg_ok = SettingsDialog(new_cfg, win._sound, parent=win)
        parsed = dlg_ok.result_settings()
        assert parsed.server_url == "wss://example.com/ws"
        assert parsed.player_name == "Адмирал"

        win._apply_settings(parsed, save=False)
        assert not win._sound.music_enabled
        assert round(win._sound.music_volume * 100) == 35
        assert round(win._sound.sfx_volume * 100) == 75
        assert not win._placement_board._animations_enabled
        assert not win._enemy_battle_board._show_last_shot
        assert win._ai_diff_combo.currentData() == "hard"
    finally:
        win.close()
        app.processEvents()
