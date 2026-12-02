"""Сетевой WebSocket-клиент и встроенный локальный сервер для игры с друзьями."""

from __future__ import annotations

import asyncio
import json
import socket
import threading
import time
from typing import Any

import uvicorn
import websockets
from PySide6.QtCore import QObject, Signal

from server.app import create_app


class NetworkClient(QObject):
    """Асинхронный WebSocket-клиент, работающий в фоновом потоке."""

    connected = Signal()
    disconnected = Signal(str)
    connection_error = Signal(str)
    status_changed = Signal(str)
    message_received = Signal(dict)

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._loop: asyncio.AbstractEventLoop | None = None
        self._thread: threading.Thread | None = None
        self._ws: Any = None
        self._session_task: asyncio.Task[Any] | None = None
        self._session_id = 0
        self._stop_event: threading.Event | None = None

    @property
    def is_connected(self) -> bool:
        return self._ws is not None and self._loop is not None

    def connect_to(self, url: str) -> None:
        """Закрывает старое соединение и подключается к указанному ws:// или wss:// адресу."""
        self.disconnect()
        self._session_id += 1
        session_id = self._session_id
        stop_event = threading.Event()
        self._stop_event = stop_event
        self._thread = threading.Thread(
            target=self._run_thread,
            args=(url, session_id, stop_event),
            daemon=True,
        )
        self._thread.start()

    def disconnect(self) -> None:
        """Корректно разрывает текущее подключение и отменяет незавершённый коннект."""
        self._session_id += 1
        if self._stop_event is not None:
            self._stop_event.set()
        loop = self._loop
        ws = self._ws
        task = self._session_task
        if loop is not None and not loop.is_closed():
            if ws is not None:
                try:
                    asyncio.run_coroutine_threadsafe(ws.close(), loop)
                except Exception:
                    pass
            if task is not None:
                try:
                    loop.call_soon_threadsafe(task.cancel)
                except Exception:
                    pass
        self._ws = None
        self._session_task = None

    def send_json(self, payload: dict[str, Any]) -> None:
        """Потокобезопасно отправляет JSON-сообщение на сервер."""
        if self._loop is None or self._ws is None:
            return
        try:
            text = json.dumps(payload, ensure_ascii=False)
            asyncio.run_coroutine_threadsafe(self._ws.send(text), self._loop)
        except Exception as exc:
            self.connection_error.emit(f"Ошибка отправки: {exc}")

    def _run_thread(
        self, url: str, session_id: int, stop_event: threading.Event
    ) -> None:
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        if session_id == self._session_id and not stop_event.is_set():
            self._loop = loop
        try:
            loop.run_until_complete(self._session_loop(url, session_id, stop_event))
        except asyncio.CancelledError:
            pass
        finally:
            if session_id == self._session_id:
                self._ws = None
                self._loop = None
                self._session_task = None
            loop.close()

    def _is_active(self, session_id: int, stop_event: threading.Event) -> bool:
        return not stop_event.is_set() and session_id == self._session_id

    async def _session_loop(
        self, url: str, session_id: int, stop_event: threading.Event
    ) -> None:
        if session_id == self._session_id:
            self._session_task = asyncio.current_task()
        if self._is_active(session_id, stop_event):
            self.status_changed.emit(
                "Подключение к серверу (облако может просыпаться до 60 сек)..."
            )

        is_cloud = url.startswith("wss://")
        started_at = time.monotonic()
        deadline = started_at + (75.0 if is_cloud else 0.0)
        attempt = 0

        while self._is_active(session_id, stop_event):
            attempt += 1
            try:
                async with websockets.connect(
                    url,
                    open_timeout=35 if is_cloud else 15,
                    ping_interval=20,
                    ping_timeout=20,
                ) as ws:
                    if not self._is_active(session_id, stop_event):
                        await ws.close()
                        return
                    self._ws = ws
                    self.connected.emit()
                    async for raw in ws:
                        if not self._is_active(session_id, stop_event):
                            break
                        try:
                            data = json.loads(raw)
                        except json.JSONDecodeError:
                            continue
                        if isinstance(data, dict) and self._is_active(session_id, stop_event):
                            self.message_received.emit(data)
                    if self._is_active(session_id, stop_event):
                        self.disconnected.emit("Соединение с сервером закрыто")
                    return
            except asyncio.CancelledError:
                return
            except Exception as exc:
                if not self._is_active(session_id, stop_event):
                    return
                now = time.monotonic()
                if is_cloud and now < deadline:
                    elapsed = int(now - started_at)
                    self.status_changed.emit(
                        f"Сервер просыпается, повторная попытка... ({elapsed} сек)"
                    )
                    await asyncio.sleep(2.5)
                    continue
                self.connection_error.emit(f"Не удалось подключиться: {exc}")
                return


class LocalServerHost:
    """Позволяет поднять встроенный сервер игры прямо на ПК пользователя."""

    def __init__(self, port: int = 8000) -> None:
        self.port = port
        self._server: uvicorn.Server | None = None
        self._thread: threading.Thread | None = None

    @property
    def is_running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def start(self, startup_timeout: float = 3.0) -> None:
        if self.is_running:
            return
        config = uvicorn.Config(
            create_app(),
            host="0.0.0.0",
            port=self.port,
            ws="websockets",
            log_level="warning",
        )
        server = uvicorn.Server(config)
        thread = threading.Thread(target=server.run, daemon=True)
        self._server = server
        self._thread = thread
        thread.start()

        deadline = time.monotonic() + startup_timeout
        while time.monotonic() < deadline:
            if server.started:
                return
            if not thread.is_alive():
                self.stop()
                raise RuntimeError(
                    f"Не удалось запустить локальный сервер на порту {self.port} (возможно, порт уже занят)."
                )
            time.sleep(0.03)

        if not server.started:
            self.stop()
            raise RuntimeError(
                f"Локальный сервер не успел запуститься на порту {self.port}."
            )

    def stop(self) -> None:
        if self._server is not None:
            self._server.should_exit = True
        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout=2.5)
        self._server = None
        self._thread = None

    @staticmethod
    def get_local_ip() -> str:
        """Возвращает локальный/VPN IP для передачи другу (если доступно)."""
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
                s.connect(("8.8.8.8", 80))
                return s.getsockname()[0]
        except OSError:
            return "127.0.0.1"
