@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo === Voice Hands: install ===
where python >nul 2>nul || (echo Python 3.12 is needed: https://www.python.org/downloads/ & pause & exit /b 1)
where claude >nul 2>nul || (echo Claude Code is needed: npm install -g @anthropic-ai/claude-code   then run: claude   and log in & pause & exit /b 1)
if not exist .venv python -m venv .venv
.venv\Scripts\python.exe -m pip install --upgrade pip
.venv\Scripts\python.exe -m pip install -r requirements.txt || (echo pip failed & pause & exit /b 1)
choice /M "Install Azerbaijani support (about 2 GB)"
if errorlevel 2 goto noaz
.venv\Scripts\python.exe -m pip install -r requirements-az.txt
:noaz
if not exist models mkdir models
if not exist models\silero_v5_ru.pt (
  echo Downloading the Russian voice (145 MB)...
  powershell -NoProfile -Command "Invoke-WebRequest https://models.silero.ai/models/tts/ru/v5_ru.pt -OutFile models\silero_v5_ru.pt"
)
if not exist models\spk_wespeaker_resnet34.onnx powershell -NoProfile -Command "Invoke-WebRequest https://github.com/k2-fsa/sherpa-onnx/releases/download/speaker-recongition-models/wespeaker_en_voxceleb_resnet34_LM.onnx -OutFile models\spk_wespeaker_resnet34.onnx"
if not exist personal.json copy personal.example.json personal.json >nul
if not exist knowledge.md copy knowledge.example.md knowledge.md >nul
powershell -NoProfile -Command "Get-StartApps | ConvertTo-Json | Out-File -Encoding utf8 apps.json"
echo.
echo Done. 1) Edit personal.json (your name, Chrome profiles, sites).  2) Run start.bat
echo Say: "Claude, open YouTube" / "Клод, открой ютуб"
pause
