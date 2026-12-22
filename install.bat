@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo === Voice Hands: install ===
where python >nul 2>nul || goto nopython
python -c "import sys; sys.exit(0 if (3, 10) <= sys.version_info[:2] <= (3, 12) else 1)" || goto badpython
where claude >nul 2>nul || goto noclaude
if not exist .venv python -m venv .venv
.venv\Scripts\python.exe -m pip install --upgrade pip
.venv\Scripts\python.exe -m pip install -r requirements.txt || goto pipfail
choice /M "Install Azerbaijani support - about 2 GB"
if errorlevel 2 goto noaz
.venv\Scripts\python.exe -m pip install -r requirements-az.txt || goto pipfail
:noaz
if not exist models mkdir models
echo Downloading the Russian voice - 145 MB...
if not exist models\silero_v5_ru.pt powershell -NoProfile -Command "$ProgressPreference='SilentlyContinue'; Invoke-WebRequest https://models.silero.ai/models/tts/ru/v5_ru.pt -OutFile models\silero_v5_ru.pt"
echo Downloading the voice-ID model - 25 MB...
if not exist models\spk_wespeaker_resnet34.onnx powershell -NoProfile -Command "$ProgressPreference='SilentlyContinue'; Invoke-WebRequest https://github.com/k2-fsa/sherpa-onnx/releases/download/speaker-recongition-models/wespeaker_en_voxceleb_resnet34_LM.onnx -OutFile models\spk_wespeaker_resnet34.onnx"
if not exist models\silero_v5_ru.pt goto dlfail
if not exist models\spk_wespeaker_resnet34.onnx goto dlfail
if not exist personal.json copy personal.example.json personal.json >nul
if not exist knowledge.md copy knowledge.example.md knowledge.md >nul
powershell -NoProfile -Command "Get-StartApps | ConvertTo-Json | Out-File -Encoding utf8 apps.json"
echo.
echo Done. 1) Edit personal.json: your name, Chrome profiles, sites.  2) Run start.bat
echo Say: "Клод, открой ютуб"
pause
exit /b 0

:nopython
echo Python 3.12 is needed: https://www.python.org/downloads/  - tick "Add Python to PATH"
pause
exit /b 1
:badpython
echo Python 3.10 - 3.12 is needed, you have:
python --version
echo Install Python 3.12: https://www.python.org/downloads/
pause
exit /b 1
:noclaude
echo Claude Code is needed: npm install -g @anthropic-ai/claude-code   then run: claude   and log in
pause
exit /b 1
:pipfail
echo Installing libraries failed. Check the internet connection and run install.bat again.
pause
exit /b 1
:dlfail
echo A model did not download. Check the internet connection and run install.bat again.
pause
exit /b 1
