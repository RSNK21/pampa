# IndicOCR setup: sign in to Hugging Face and download bodhan-ai/indic-ocr into models\indic-ocr, install GPU PyTorch
param([switch]$NewLogin)
$ErrorActionPreference = "Continue"
Set-Location $PSScriptRoot
Start-Transcript -Path (Join-Path $PSScriptRoot "indic_ocr_log.txt") -Force | Out-Null
$py = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"
$hf = Join-Path $PSScriptRoot ".venv\Scripts\hf.exe"
& $py -m pip install --upgrade "huggingface_hub>=0.34" --quiet
& $hf auth whoami
if ($NewLogin -or $LASTEXITCODE -ne 0) {
    Write-Host ""
    Write-Host "Paste your Hugging Face READ token below when asked (it stays on this PC)." -ForegroundColor Yellow
    & $hf auth login --force
    & $hf auth whoami
}
Write-Host "Downloading bodhan-ai/indic-ocr (about 1.9 GB)..." -ForegroundColor Cyan
& $py -c "from huggingface_hub import snapshot_download as d; print('SNAPSHOT_AT', d('bodhan-ai/indic-ocr', local_dir='models/indic-ocr'))"
if (-not (Test-Path "models\indic-ocr\indic_ocr.py")) {
    Write-Host "INDIC_DOWNLOAD_FAILED (did you accept the licence on the model page?)" -ForegroundColor Red
    Stop-Transcript | Out-Null; exit 1
}
Write-Host "INDIC_DOWNLOAD_OK" -ForegroundColor Green

Write-Host "Installing PyTorch for your NVIDIA GPU (CUDA 13, about 3 GB)..." -ForegroundColor Cyan
& $py -m pip install torch torchvision --index-url https://download.pytorch.org/whl/cu130
Write-Host "Installing IndicOCR requirements..." -ForegroundColor Cyan
& $py -m pip install -r "models\indic-ocr\requirements.txt"

Write-Host "Checking..." -ForegroundColor Cyan
& $py -c "import sys,torch,torchvision,transformers; print('torch',torch.__version__,'| cuda:',torch.cuda.get_device_name(0) if torch.cuda.is_available() else 'NO'); sys.path.insert(0,'models/indic-ocr'); from indic_ocr import IndicOCR; print('INDIC_IMPORT_OK')"
Write-Host "INDIC_SETUP_DONE" -ForegroundColor Green
Stop-Transcript | Out-Null
