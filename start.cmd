@echo off
cd /d "%~dp0"
set RT_GPU_WAIT=0
python -B serve.py
pause
