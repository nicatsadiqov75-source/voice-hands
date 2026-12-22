@echo off
cd /d "%~dp0"
rem watchdog.py starts main.py and restarts it if it crashes, hangs or loses the microphone
start "" ".venv\Scripts\pythonw.exe" watchdog.py
