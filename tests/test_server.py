"""Интеграционные тесты WebSocket-сервера Морского боя."""

import random
from fastapi.testclient import TestClient

from core import Board
from server.app import create_app


def _make_ships(seed: int):
    board = Board()
    board.place_fleet_randomly(rng=random.Random(seed))
    return board, board.export_ships()


def test_health_endpoint():
    client = TestClient(create_app())
    resp = client.get("/health")
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "ok"
    assert data["active_rooms"] == 0


def test_full_online_match_and_rematch():
    client = TestClient(create_app())
    b1, ships1 = _make_ships(1)
    b2, ships2 = _make_ships(2)

    with client.websocket_connect("/ws") as ws1:
        ws1.send_json({"type": "create_room", "name": "Алекс"})
        created = ws1.receive_json()
        assert created["type"] == "room_created"
        code = created["code"]

        with client.websocket_connect("/ws") as ws2:
            ws2.send_json({"type": "join_room", "code": code, "name": "Борис"})
            joined = ws2.receive_json()
            assert joined["type"] == "room_joined"
            assert joined["opponent_name"] == "Алекс"

            opp_joined = ws1.receive_json()
            assert opp_joined["type"] == "opponent_joined"
            assert opp_joined["opponent_name"] == "Борис"

            assert ws1.receive_json()["type"] == "phase_placing"
            assert ws2.receive_json()["type"] == "phase_placing"

            # Неверная расстановка отклоняется
            ws1.send_json({"type": "place_ships", "ships": ships1[:-1]})
            err = ws1.receive_json()
            assert err["type"] == "error"

            # Корректная расстановка
            ws1.send_json({"type": "place_ships", "ships": ships1})
            assert ws2.receive_json()["type"] == "opponent_ready"

            ws2.send_json({"type": "place_ships", "ships": ships2})
            assert ws1.receive_json()["type"] == "opponent_ready"

            start1 = ws1.receive_json()
            start2 = ws2.receive_json()
            assert start1["type"] == "game_started"
            assert start2["type"] == "game_started"
            assert start1["your_turn"] is True
            assert start2["your_turn"] is False

            # Попытка выстрелить вне очереди
            ws2.send_json({"type": "fire", "row": 0, "col": 0})
            assert ws2.receive_json()["type"] == "error"

            # Игрок 1 последовательно топит все корабли игрока 2
            ship_cells_p2 = [cell for ship in b2.ships for cell in ship.cells]
            for idx, (r, c) in enumerate(ship_cells_p2):
                ws1.send_json({"type": "fire", "row": r, "col": c})
                res1 = ws1.receive_json()
                res2 = ws2.receive_json()
                assert res1["type"] == "shot_result"
                assert res2["type"] == "shot_result"
                assert res1["you_shot"] is True
                assert res2["you_shot"] is False
                if idx == len(ship_cells_p2) - 1:
                    assert res1["outcome"] == "win"

            over1 = ws1.receive_json()
            over2 = ws2.receive_json()
            assert over1["type"] == "game_over" and over1["you_won"] is True
            assert over2["type"] == "game_over" and over2["you_won"] is False
            assert len(over1["enemy_ships"]) == 10

            # Реванш
            ws1.send_json({"type": "rematch"})
            assert ws1.receive_json()["type"] == "rematch_requested"
            assert ws2.receive_json()["type"] == "rematch_requested"

            ws2.send_json({"type": "rematch"})
            assert ws1.receive_json()["type"] == "rematch_requested"
            assert ws2.receive_json()["type"] == "rematch_requested"
            assert ws1.receive_json()["type"] == "rematch_started"
            assert ws2.receive_json()["type"] == "rematch_started"

        # Когда ws2 закрывается, ws1 получает opponent_disconnected
        disc = ws1.receive_json()
        assert disc["type"] == "opponent_disconnected"


def test_server_edge_cases_and_chat_ping():
    client = TestClient(create_app())
    _, ships1 = _make_ships(10)
    _, ships2 = _make_ships(20)

    with client.websocket_connect("/ws") as ws1:
        ws1.send_json({"type": "ping"})
        assert ws1.receive_json()["type"] == "pong"

        ws1.send_json({"type": "create_room", "name": "Капитан"})
        code = ws1.receive_json()["code"]

        # Попытка войти в собственную комнату не должна ломать сервер
        ws1.send_json({"type": "join_room", "code": code, "name": "Капитан"})
        err_self = ws1.receive_json()
        assert err_self["type"] == "error"

        # Попытка войти в несуществующую комнату
        with client.websocket_connect("/ws") as ws_bad:
            ws_bad.send_json({"type": "join_room", "code": "ZZZZ", "name": "Гость"})
            assert ws_bad.receive_json()["type"] == "error"

        with client.websocket_connect("/ws") as ws2:
            ws2.send_json({"type": "join_room", "code": code, "name": "Штурман"})
            assert ws2.receive_json()["type"] == "room_joined"
            assert ws1.receive_json()["type"] == "opponent_joined"
            assert ws1.receive_json()["type"] == "phase_placing"
            assert ws2.receive_json()["type"] == "phase_placing"

            # Третий игрок не может зайти в заполненную комнату
            with client.websocket_connect("/ws") as ws3:
                ws3.send_json({"type": "join_room", "code": code, "name": "Лишний"})
                assert ws3.receive_json()["type"] == "error"

            # Чат
            ws1.send_json({"type": "chat", "text": "Привет!"})
            c1 = ws1.receive_json()
            c2 = ws2.receive_json()
            assert c1["type"] == "chat" and c1["by_you"] is True
            assert c2["type"] == "chat" and c2["by_you"] is False

            ws1.send_json({"type": "place_ships", "ships": ships1})
            assert ws2.receive_json()["type"] == "opponent_ready"
            ws2.send_json({"type": "place_ships", "ships": ships2})
            assert ws1.receive_json()["type"] == "opponent_ready"
            assert ws1.receive_json()["type"] == "game_started"
            assert ws2.receive_json()["type"] == "game_started"

            # Некорректные координаты выстрела (bool / str) отклоняются
            ws1.send_json({"type": "fire", "row": True, "col": 0})
            assert ws1.receive_json()["type"] == "error"
            ws1.send_json({"type": "fire", "row": "bad", "col": 0})
            assert ws1.receive_json()["type"] == "error"
