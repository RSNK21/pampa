<#
.SYNOPSIS
    One-click Windows setup for Pampa (ಪಂಪ) — 100% Local Kannada Book Revival App.
.DESCRIPTION
    1. Creates a local Python virtual environment (.venv)
    2. Installs Windows Python dependencies (zero macOS/MLX deps)
    3. Downloads & packs V. Krishna's Alar Kannada-English Dictionary (150,000+ entries, ODbL-1.0) into data\pampa_dict.sqlite
    4. Downloads Noto Serif Kannada & Tiro Kannada TTF fonts into fonts\ for 0-missing-glyph LuaLaTeX PDFs
    5. Checks for Ollama (Gemma 4 E2B), llama.cpp, and MiKTeX LuaLaTeX on Windows
#>

$ErrorActionPreference = "Continue"
Set-Location $PSScriptRoot

Write-Host "============================================================" -ForegroundColor Yellow
Write-Host "  ಪಂಪ (Pampa) — Windows Local Setup" -ForegroundColor Yellow
Write-Host "============================================================" -ForegroundColor Yellow

# 1. Check Python 3.10+
$python = Get-Command python -ErrorAction SilentlyContinue
if (-not $python -and -not (Test-Path ".venv\Scripts\python.exe")) {
    Write-Error "Python 3.10+ not found. Install via: winget install Python.Python.3.11"
    exit 1
}

# 2. Create & activate .venv
if (-not (Test-Path ".venv")) {
    Write-Host "[1/5] Creating Python virtual environment (.venv)..." -ForegroundColor Cyan
    python -m venv .venv
}
$venvPy = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"
$venvPip = Join-Path $PSScriptRoot ".venv\Scripts\pip.exe"

Write-Host "[2/5] Installing core Windows Python packages..." -ForegroundColor Cyan
& $venvPy -m pip install --upgrade pip --quiet
& $venvPip install -r requirements.txt

# 3. Build offline Kannada dictionary (Alar 150,000+ entries + Halegannada seed)
Write-Host "[3/5] Building offline Kannada SQLite dictionary (Alar + Halegannada)..." -ForegroundColor Cyan
if ((Test-Path "data\pampa_dict.sqlite") -and ((Get-Item "data\pampa_dict.sqlite").Length -gt 10MB)) {
    Write-Host "  Full Alar dictionary already present, skipping download." -ForegroundColor Green
} else { try {
    & $venvPy scripts\build_dictionary.py --download-alar
} catch {
    Write-Warning "Could not download Alar corpus (offline?). Using pre-seeded Halegannada SQLite DB."
    & $venvPy scripts\build_dictionary.py
} }

# 4. Download fonts and Kannada OCR data (skipped if already present)
Write-Host "[4/5] Fetching Kannada fonts and Tesseract Kannada data..." -ForegroundColor Cyan
New-Item -ItemType Directory -Force -Path "fonts", "tessdata" | Out-Null
$downloads = [ordered]@{
    "fonts\TiroKannada-Regular.ttf"      = "https://raw.githubusercontent.com/google/fonts/main/ofl/tirokannada/TiroKannada-Regular.ttf"
    "fonts\NotoSerifKannada-Regular.ttf" = "https://raw.githubusercontent.com/google/fonts/main/ofl/notoserifkannada/NotoSerifKannada%5Bwght%5D.ttf"
    "tessdata\kan.traineddata"           = "https://raw.githubusercontent.com/tesseract-ocr/tessdata_best/main/kan.traineddata"
    "tessdata\eng.traineddata"           = "https://raw.githubusercontent.com/tesseract-ocr/tessdata_best/main/eng.traineddata"
}
$ProgressPreference = "SilentlyContinue"   # makes Invoke-WebRequest much faster
foreach ($kv in $downloads.GetEnumerator()) {
    if (-not (Test-Path $kv.Key)) {
        try {
            Invoke-WebRequest -UseBasicParsing -Uri $kv.Value -OutFile $kv.Key -TimeoutSec 300
            Write-Host "  Downloaded $($kv.Key)" -ForegroundColor Green
        } catch {
            Write-Warning "  Could not download $($kv.Key). Check your internet connection and run setup again."
        }
    }
}

# 5. Inspect optional Windows AI & TeX tools
Write-Host "[5/5] Checking Windows local AI & LuaLaTeX tools..." -ForegroundColor Cyan
$hasOllama = Get-Command ollama -ErrorAction SilentlyContinue
$hasLuaTex = Get-Command lualatex -ErrorAction SilentlyContinue
$hasLlama  = Get-Command llama-server -ErrorAction SilentlyContinue

if ($hasOllama) {
    Write-Host "  [OK] Ollama found. Pull Gemma 4 E2B (~2.8 GB) with:" -ForegroundColor Green
    Write-Host "       ollama pull hf.co/ggml-org/gemma-4-E2B-it-GGUF:Q4_0" -ForegroundColor White
} else {
    Write-Host "  [OPTIONAL] Install Ollama for local Gemma 4 E2B proofreading:" -ForegroundColor Yellow
    Write-Host "       winget install Ollama.Ollama" -ForegroundColor White
}

if ($hasLlama) {
    Write-Host "  [OK] llama.cpp found (supports IndicOCR GGUF & Gemma 4 GGUF on Windows CPU/Vulkan/CUDA)." -ForegroundColor Green
} else {
    Write-Host "  [OPTIONAL] Install llama.cpp for IndicOCR GGUF on Windows:" -ForegroundColor Yellow
    Write-Host "       winget install llama.cpp" -ForegroundColor White
}

if ($hasLuaTex) {
    Write-Host "  [OK] LuaLaTeX found (6x9 / 1/8th Crown / A5 print PDFs ready)." -ForegroundColor Green
} else {
    Write-Host "  [OPTIONAL] Install MiKTeX for one-click LuaLaTeX PDF compilation:" -ForegroundColor Yellow
    Write-Host "       winget install MiKTeX.MiKTeX" -ForegroundColor White
}

Write-Host ""
Write-Host "Setup complete! Double-click run_pampa.bat to launch Pampa." -ForegroundColor Green
