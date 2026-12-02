@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo Запуск локального сервера Морского боя на порту 8000...
".venv\Scripts\python.exe" run_server.py
pause
