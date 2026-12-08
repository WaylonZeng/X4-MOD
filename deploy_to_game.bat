@echo off
rem Copy the mod into the game's extensions folder.
rem Set X4_GAME to your install root, or edit the default path below.
if not defined X4_GAME set "X4_GAME=C:\Program Files (x86)\Steam\steamapps\common\X4 Foundations"
set "GAME=%X4_GAME%"
cd /d "%~dp0"
if not exist "%GAME%\extensions" (
  echo Game folder not found: %GAME%
  pause
  exit /b 1
)
robocopy "extensions\ai_comms" "%GAME%\extensions\ai_comms" /E /XD __pycache__ /NFL /NDL /NJH
echo.
echo Done. MD only changed: type /refreshmd in game chat. Python changed: restart pipe server. New files: restart game.
pause
