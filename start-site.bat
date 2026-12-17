@echo off
rem Запуск сайта Sauda одной командой: двойной клик по файлу или Ctrl+Shift+B в VS Code.
chcp 65001 >nul
cd /d "%~dp0backend"

if not exist ".venv\Scripts\python.exe" (
  echo Первый запуск: создаю окружение Python и ставлю зависимости...
  python -m venv .venv || (echo Не найден Python 3.12. Установите его с python.org & pause & exit /b 1)
  ".venv\Scripts\python.exe" -m pip install -r requirements.txt || (pause & exit /b 1)
)

netstat -ano | findstr /r /c:":8010 .*LISTENING" >nul && (
  echo Сайт уже запущен: открываю http://127.0.0.1:8010
  start "" http://127.0.0.1:8010
  exit /b 0
)

echo Сайт: http://127.0.0.1:8010   (остановить: Ctrl+C)
start "" /b powershell -NoProfile -Command "Start-Sleep 3; Start-Process http://127.0.0.1:8010"
".venv\Scripts\python.exe" -m uvicorn app.main:app --port 8010 --reload --reload-dir app
