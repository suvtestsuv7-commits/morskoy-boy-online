"""FastAPI WebSocket-сервер для игры Морской бой."""

from __future__ import annotations

import json
from fastapi import FastAPI, WebSocket, WebSocketDisconnect

from .room_manager import RoomManager


def create_app() -> FastAPI:
    """Создаёт и настраивает экземпляр FastAPI с WebSocket-эндпоинтом."""
    application = FastAPI(title="Battleship Online Server", version="0.1.0")
    manager = RoomManager()
    application.state.room_manager = manager

    @application.get("/")
    @application.get("/health")
    async def health() -> dict[str, object]:
        return {
            "status": "ok",
            "active_rooms": len(manager.rooms),
        }

    @application.websocket("/ws")
    async def websocket_endpoint(websocket: WebSocket) -> None:
        await websocket.accept()
        try:
            while True:
                raw_text = await websocket.receive_text()
                try:
                    data = json.loads(raw_text)
                except json.JSONDecodeError:
                    await websocket.send_json(
                        {"type": "error", "message": "Некорректный JSON"}
                    )
                    continue
                await manager.handle_message(websocket, data)
        except WebSocketDisconnect:
            await manager.handle_disconnect(websocket)
        except Exception:
            await manager.handle_disconnect(websocket)

    return application


app = create_app()
