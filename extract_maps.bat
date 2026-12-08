@echo off
rem Extract galaxy/map files from the game for Claude (read only, does not change the game).
if not defined X4_GAME set "X4_GAME=C:\Program Files (x86)\Steam\steamapps\common\X4 Foundations"
set "GAME=%X4_GAME%"
cd /d "%~dp0"
python -X utf8 tools\extract_maps.py "%GAME%"
pause
