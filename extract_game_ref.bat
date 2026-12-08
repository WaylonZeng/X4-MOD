@echo off
rem Extract reference files (ship orders, script properties) from the game install.
if not defined X4_GAME set "X4_GAME=C:\Program Files (x86)\Steam\steamapps\common\X4 Foundations"
set "GAME=%X4_GAME%"
cd /d "%~dp0"
python -X utf8 tools\extract_game_ref.py "%GAME%"
pause
