"""Точка входа для локального или облачного запуска сервера Морского боя."""

import os
import uvicorn


def main() -> None:
    port = int(os.environ.get("PORT", 8000))
    uvicorn.run("server.app:app", host="0.0.0.0", port=port, log_level="info")


if __name__ == "__main__":
    main()
