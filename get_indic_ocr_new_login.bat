@echo off
cd /d "%~dp0"
echo This signs in to Hugging Face again with a NEW token, replacing the saved login.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0get_indic_ocr.ps1" -NewLogin
pause
