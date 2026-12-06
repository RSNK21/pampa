@echo off
title Pampa (ಪಂಪ) — Local Kannada Book Revival
cd /d "%~dp0"
chcp 65001 >nul
set "PATH=C:\Program Files\Tesseract-OCR;%LOCALAPPDATA%\Programs\Tesseract-OCR;%PATH%"
set "TESSDATA_PREFIX=%~dp0tessdata"
set "PYTHONUTF8=1"
set "USE_HUB_KERNELS=NO"
set "HF_HUB_DISABLE_SYMLINKS_WARNING=1"
if exist "models\indic-ocr\indic_ocr.py" set "PAMPA_INDIC_OCR_DIR=%~dp0models\indic-ocr"
if exist "ollama_model.txt" set /p PAMPA_GEMMA_OLLAMA_MODEL=<"ollama_model.txt"
if not exist ".venv\Scripts\python.exe" (
    echo Virtual environment not found. Running setup.bat first...
    call setup.bat
)
".venv\Scripts\python.exe" app.py
pause
