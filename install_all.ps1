# Pampa full installer: Python venv, Tesseract, Ollama + Gemma 4 E2B, then checks.
# Safe to run again; finished steps are skipped. Log: install_log.txt
$ErrorActionPreference = "Continue"
Set-Location $PSScriptRoot
Start-Transcript -Path (Join-Path $PSScriptRoot "install_log.txt") -Force | Out-Null
function Step($m) { Write-Host "`n=== $m ===" -ForegroundColor Cyan }
function Refresh-Path {
    $env:Path = [Environment]::GetEnvironmentVariable("Path","Machine") + ";" + [Environment]::GetEnvironmentVariable("Path","User")
}
$wingetArgs = @("--exact","--silent","--accept-source-agreements","--accept-package-agreements")

Step "1. Python"
$pyExe = $null
foreach ($v in @("3.12","3.11","3.13","3.10")) {
    $p = & py "-$v" -c "import sys;print(sys.executable)" 2>$null
    if ($LASTEXITCODE -eq 0 -and $p) { $pyExe = $p.Trim(); break }
}
if (-not $pyExe) {
    Write-Host "No suitable Python found, installing Python 3.12..."
    winget install --id Python.Python.3.12 @wingetArgs
    Refresh-Path
    $p = & py -3.12 -c "import sys;print(sys.executable)" 2>$null
    if ($p) { $pyExe = $p.Trim() }
}
if (-not $pyExe) { Write-Host "PYTHON_FAILED"; Stop-Transcript; exit 1 }
Write-Host "Using Python: $pyExe"
if (-not (Test-Path ".venv\Scripts\python.exe")) { & $pyExe -m venv .venv }

Step "2. Pampa packages, dictionary, fonts (setup.ps1)"
& powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $PSScriptRoot "setup.ps1")

Step "3. Tesseract OCR"
$tessExe = @("C:\Program Files\Tesseract-OCR\tesseract.exe", "$env:LOCALAPPDATA\Programs\Tesseract-OCR\tesseract.exe") | Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $tessExe) {
    winget install --id UB-Mannheim.TesseractOCR @wingetArgs
    $tessExe = @("C:\Program Files\Tesseract-OCR\tesseract.exe", "$env:LOCALAPPDATA\Programs\Tesseract-OCR\tesseract.exe") | Where-Object { Test-Path $_ } | Select-Object -First 1
}
if ($tessExe) {
    $env:TESSDATA_PREFIX = Join-Path $PSScriptRoot "tessdata"
    Write-Host "Tesseract: $tessExe"
    & $tessExe --list-langs
} else { Write-Host "TESSERACT_FAILED" }

Step "4. Ollama + Gemma 4 E2B proofreader"
$ollama = (Get-Command ollama -ErrorAction SilentlyContinue).Source
if (-not $ollama) { $ollama = "$env:LOCALAPPDATA\Programs\Ollama\ollama.exe" }
if (-not (Test-Path $ollama)) {
    winget install --id Ollama.Ollama @wingetArgs
    Refresh-Path
}
if (Test-Path $ollama) {
    try { Invoke-WebRequest -UseBasicParsing http://127.0.0.1:11434/api/tags -TimeoutSec 3 | Out-Null }
    catch { Start-Process -WindowStyle Hidden $ollama -ArgumentList "serve"; Start-Sleep 6 }
    & $ollama pull "hf.co/ggml-org/gemma-4-E2B-it-GGUF:Q4_0"
    if ($LASTEXITCODE -ne 0) {
        Write-Host "GGUF tag failed, pulling gemma4:e2b instead"
        & $ollama pull "gemma4:e2b"
        if ($LASTEXITCODE -eq 0) { Set-Content -Path "ollama_model.txt" -Value "gemma4:e2b" }
    }
    & $ollama list
} else { Write-Host "OLLAMA_FAILED" }

Step "5. Hardware check"
Get-CimInstance Win32_VideoController | Select-Object Name, AdapterRAM | Format-Table -AutoSize
$ram = [math]::Round((Get-CimInstance Win32_ComputerSystem).TotalPhysicalMemory / 1GB, 1)
Write-Host "RAM_GB: $ram"
if (Get-Command nvidia-smi -ErrorAction SilentlyContinue) { nvidia-smi } else { Write-Host "NO_NVIDIA_SMI" }

Write-Host "`nINSTALL_DONE"
Stop-Transcript | Out-Null
