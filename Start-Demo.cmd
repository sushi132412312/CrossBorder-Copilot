@echo off
cd /d "%~dp0"
set "LOCAL_MODEL="
if exist ".local\qwen.gguf" if exist ".local\llama\llama-server.exe" set "LOCAL_MODEL=--local"
python app.py %LOCAL_MODEL% --port 0 --open
if errorlevel 1 pause
