@echo off
cd /d "%~dp0"
chcp 65001 >nul
set "PATH=C:\Program Files\Tesseract-OCR;%LOCALAPPDATA%\Programs\Ollama;%PATH%"
set "TESSDATA_PREFIX=%~dp0tessdata"
set "PYTHONUTF8=1"
set "USE_HUB_KERNELS=NO"
set "HF_HUB_DISABLE_SYMLINKS_WARNING=1"
if exist "models\indic-ocr\indic_ocr.py" set "PAMPA_INDIC_OCR_DIR=%~dp0models\indic-ocr"
echo Running Pampa on samples\kannada_test_page.pdf ...
".venv\Scripts\python.exe" app.py --cli samples\kannada_test_page.pdf --title "Pampa test" --out workspace_jobs\cli_sample
echo.
echo Output is in workspace_jobs\cli_sample\exports
pause
