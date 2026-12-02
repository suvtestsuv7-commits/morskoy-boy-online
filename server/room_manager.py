"""Менеджер игровых комнат и античит-логика мультиплеера."""

from __future__ import annotations

import random
import string
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Protocol

from core import Board, ShotOutcome


class WebSocketLike(Protocol):
    """Минимальный интерфейс WebSocket-подключения для удобного тестирования."""

    async def send_json(self, data: Any) -> None: ...


class RoomPhase(str, Enum):
    """Текущая фаза игровой комнаты."""

    LOBBY = "lobby"
    PLACING = "placing"
    PLAYING = "playing"
    FINISHED = "finished"


CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"


@dataclass
class PlayerSlot:
    """Состояние одного игрока в комнате."""

    player_id: str  # "p1" или "p2"
    name: str
    ws: WebSocketLike
    board: Board | None = None
    ready: bool = False
    rematch_requested: bool = False


@dataclass
class Room:
    """Игровая комната на двух игроков."""

    code: str
    players: dict[str, PlayerSlot] = field(default_factory=dict)
    phase: RoomPhase = RoomPhase.LOBBY
    current_turn: str = "p1"
    winner: str | None = None
    first_starter: str = "p1"

    def opponent_of(self, player_id: str) -> PlayerSlot | None:
        other_id = "p2" if player_id == "p1" else "p1"
        return self.players.get(other_id)


class RoomManager:
    """Управляет комнатами, подключениями и игровыми событиями."""

    def __init__(self, rng: random.Random | None = None) -> None:
        self._rng = rng or random.Random()
        self.rooms: dict[str, Room] = {}
        self._ws_index: dict[int, tuple[str, str]] = {}  # id(ws) -> (room_code, player_id)

    def _generate_code(self, length: int = 4) -> str:
        for _ in range(100):
            code = "".join(self._rng.choice(CODE_ALPHABET) for _ in range(length))
            if code not in self.rooms:
                return code
        return "".join(self._rng.choice(CODE_ALPHABET) for _ in range(length + 2))

    @staticmethod
    def _sanitize_name(name: Any, fallback: str) -> str:
        if not isinstance(name, str):
            return fallback
        cleaned = name.strip()[:20]
        return cleaned or fallback

    async def _send(self, ws: WebSocketLike, payload: dict[str, Any]) -> None:
        try:
            await ws.send_json(payload)
        except Exception:
            pass

    async def _send_error(self, ws: WebSocketLike, message: str) -> None:
        await self._send(ws, {"type": "error", "message": message})

    async def handle_message(self, ws: WebSocketLike, data: dict[str, Any]) -> None:
        """Маршрутизирует входящее JSON-сообщение от клиента."""
        if not isinstance(data, dict):
            await self._send_error(ws, "Неверный формат сообщения")
            return

        msg_type = data.get("type")
        if msg_type == "ping":
            await self._send(ws, {"type": "pong"})
            return
        if msg_type == "create_room":
            await self._on_create_room(ws, data)
            return
        if msg_type == "join_room":
            await self._on_join_room(ws, data)
            return

        binding = self._ws_index.get(id(ws))
        if binding is None:
            await self._send_error(ws, "Вы не находитесь в игровой комнате")
            return

        room_code, player_id = binding
        room = self.rooms.get(room_code)
        if room is None or player_id not in room.players:
            await self._send_error(ws, "Комната больше не существует")
            return

        if msg_type == "place_ships":
            await self._on_place_ships(room, player_id, data)
        elif msg_type == "fire":
            await self._on_fire(room, player_id, data)
        elif msg_type == "rematch":
            await self._on_rematch(room, player_id)
        elif msg_type == "chat":
            await self._on_chat(room, player_id, data)
        else:
            await self._send_error(ws, f"Неизвестная команда: {msg_type!r}")

    async def handle_disconnect(self, ws: WebSocketLike) -> None:
        """Очищает ресурсы и уведомляет второго игрока при отключении."""
        binding = self._ws_index.pop(id(ws), None)
        if binding is None:
            return
        room_code, player_id = binding
        room = self.rooms.get(room_code)
        if room is None:
            return

        opponent = room.opponent_of(player_id)
        room.players.pop(player_id, None)

        if opponent is not None:
            await self._send(opponent.ws, {"type": "opponent_disconnected"})
            self._ws_index.pop(id(opponent.ws), None)

        self.rooms.pop(room_code, None)

    async def _on_create_room(self, ws: WebSocketLike, data: dict[str, Any]) -> None:
        if id(ws) in self._ws_index:
            await self.handle_disconnect(ws)

        code = self._generate_code()
        name = self._sanitize_name(data.get("name"), "Игрок 1")
        room = Room(code=code)
        room.players["p1"] = PlayerSlot(player_id="p1", name=name, ws=ws)
        self.rooms[code] = room
        self._ws_index[id(ws)] = (code, "p1")

        await self._send(
            ws,
            {
                "type": "room_created",
                "code": code,
                "player_id": "p1",
                "name": name,
            },
        )

    async def _on_join_room(self, ws: WebSocketLike, data: dict[str, Any]) -> None:
        raw_code = data.get("code", "")
        code = str(raw_code).strip().upper()
        room = self.rooms.get(code)
        if room is None:
            await self._send_error(ws, f"Комната {code!r} не найдена")
            return

        existing = self._ws_index.get(id(ws))
        if existing is not None and existing[0] == code:
            await self._send_error(ws, "Вы уже находитесь в этой комнате")
            return

        if len(room.players) >= 2 or "p2" in room.players:
            await self._send_error(ws, "Комната уже заполнена")
            return

        if existing is not None:
            await self.handle_disconnect(ws)

        name = self._sanitize_name(data.get("name"), "Игрок 2")
        p1 = room.players["p1"]
        p2 = PlayerSlot(player_id="p2", name=name, ws=ws)
        room.players["p2"] = p2
        room.phase = RoomPhase.PLACING
        self._ws_index[id(ws)] = (code, "p2")

        await self._send(
            ws,
            {
                "type": "room_joined",
                "code": code,
                "player_id": "p2",
                "name": name,
                "opponent_name": p1.name,
            },
        )
        await self._send(
            p1.ws,
            {
                "type": "opponent_joined",
                "opponent_name": p2.name,
            },
        )
        for slot in room.players.values():
            await self._send(slot.ws, {"type": "phase_placing"})

    async def _on_place_ships(
        self, room: Room, player_id: str, data: dict[str, Any]
    ) -> None:
        if room.phase is not RoomPhase.PLACING:
            await self._send_error(
                room.players[player_id].ws,
                "Сейчас нельзя расставлять корабли",
            )
            return

        player = room.players[player_id]
        try:
            board = Board.from_ships_data(data.get("ships"))
        except Exception as exc:
            await self._send_error(player.ws, f"Некорректная расстановка: {exc}")
            return

        player.board = board
        player.ready = True

        opponent = room.opponent_of(player_id)
        if opponent is not None:
            await self._send(opponent.ws, {"type": "opponent_ready"})

        if (
            len(room.players) == 2
            and all(slot.ready and slot.board is not None for slot in room.players.values())
        ):
            room.phase = RoomPhase.PLAYING
            room.current_turn = room.first_starter
            starter_name = room.players[room.current_turn].name
            for pid, slot in room.players.items():
                await self._send(
                    slot.ws,
                    {
                        "type": "game_started",
                        "your_turn": pid == room.current_turn,
                        "current_turn_name": starter_name,
                    },
                )

    async def _on_fire(self, room: Room, player_id: str, data: dict[str, Any]) -> None:
        player = room.players[player_id]
        if room.phase is not RoomPhase.PLAYING:
            await self._send_error(player.ws, "Бой сейчас не активен")
            return
        if room.current_turn != player_id:
            await self._send_error(player.ws, "Сейчас ход противника")
            return

        opponent = room.opponent_of(player_id)
        if opponent is None or opponent.board is None or player.board is None:
            await self._send_error(player.ws, "Противник не найден")
            return

        try:
            raw_row = data["row"]
            raw_col = data["col"]
            if (
                isinstance(raw_row, bool)
                or isinstance(raw_col, bool)
                or not isinstance(raw_row, int)
                or not isinstance(raw_col, int)
            ):
                raise ValueError("Координаты выстрела должны быть целыми числами")
            row = raw_row
            col = raw_col
            result = opponent.board.receive_shot(row, col)
        except (KeyError, TypeError, ValueError) as exc:
            await self._send_error(player.ws, f"Некорректный выстрел: {exc}")
            return

        if result.outcome is ShotOutcome.WIN:
            room.phase = RoomPhase.FINISHED
            room.winner = player_id
            next_turn_player = player_id
        elif result.keeps_turn:
            next_turn_player = player_id
        else:
            next_turn_player = opponent.player_id
            room.current_turn = next_turn_player

        p1_rem = room.players["p1"].board.remaining_ship_counts()  # type: ignore[union-attr]
        p2_rem = room.players["p2"].board.remaining_ship_counts()  # type: ignore[union-attr]
        rem_by_pid = {"p1": p1_rem, "p2": p2_rem}

        for pid, slot in room.players.items():
            other_pid = "p2" if pid == "p1" else "p1"
            await self._send(
                slot.ws,
                {
                    "type": "shot_result",
                    "shooter": player_id,
                    "you_shot": pid == player_id,
                    "row": row,
                    "col": col,
                    "outcome": result.outcome.value,
                    "auto_misses": [[r, c] for r, c in result.auto_misses],
                    "sunk_ship": result.sunk_ship.to_dict() if result.sunk_ship else None,
                    "next_turn_is_yours": (
                        room.phase is RoomPhase.PLAYING and pid == next_turn_player
                    ),
                    "your_remaining": rem_by_pid[pid],
                    "enemy_remaining": rem_by_pid[other_pid],
                },
            )

        if room.phase is RoomPhase.FINISHED:
            for pid, slot in room.players.items():
                other_slot = room.opponent_of(pid)
                enemy_ships = (
                    other_slot.board.export_ships()
                    if other_slot and other_slot.board
                    else []
                )
                await self._send(
                    slot.ws,
                    {
                        "type": "game_over",
                        "you_won": pid == player_id,
                        "winner_name": player.name,
                        "enemy_ships": enemy_ships,
                    },
                )

    async def _on_rematch(self, room: Room, player_id: str) -> None:
        if room.phase is not RoomPhase.FINISHED:
            await self._send_error(room.players[player_id].ws, "Партия ещё не завершена")
            return

        player = room.players[player_id]
        if player.rematch_requested:
            return
        player.rematch_requested = True
        opponent = room.opponent_of(player_id)

        await self._send(player.ws, {"type": "rematch_requested", "by_you": True})
        if opponent is not None:
            await self._send(opponent.ws, {"type": "rematch_requested", "by_you": False})

        if len(room.players) == 2 and all(s.rematch_requested for s in room.players.values()):
            room.phase = RoomPhase.PLACING
            room.winner = None
            room.first_starter = "p2" if room.first_starter == "p1" else "p1"
            room.current_turn = room.first_starter
            for slot in room.players.values():
                slot.board = None
                slot.ready = False
                slot.rematch_requested = False
                await self._send(slot.ws, {"type": "rematch_started"})

    async def _on_chat(self, room: Room, player_id: str, data: dict[str, Any]) -> None:
        raw_text = data.get("text", "")
        if not isinstance(raw_text, str):
            return
        text = raw_text.strip()[:200]
        if not text:
            return
        sender_name = room.players[player_id].name
        for pid, slot in room.players.items():
            await self._send(
                slot.ws,
                {
                    "type": "chat",
                    "sender": sender_name,
                    "by_you": pid == player_id,
                    "text": text,
                },
            )
