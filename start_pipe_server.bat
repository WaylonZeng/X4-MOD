@echo off
cd /d "%~dp0"
echo [1/2] Installing pywin32 + pynput (only slow the first time; pynput is for the panel hotkey)...
python -m pip install --quiet pywin32 pynput
echo [2/2] Starting X4 Python Pipe Server. Keep this window open while playing.
python -X utf8 "_deps\X4_Python_Pipe_Server\Main.py"
pause
