"""Серверный модуль для онлайн-мультиплеера Морского боя."""

from .app import app, create_app
from .room_manager import RoomManager

__all__ = ["RoomManager", "app", "create_app"]
