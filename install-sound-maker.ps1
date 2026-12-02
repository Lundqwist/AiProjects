# Installs the sound-effects model for AI Workbench's movies: AudioLDM 2 (cvssp/audioldm2, CC BY-NC-SA 4.0,
# non-commercial use), ~4.5 GB of .safetensors into .\.hf (the duplicate .bin weights are skipped).
# It makes the ambience and sound effects of every scene (rain, footsteps, crows, a creaking door).
# Needs the Create packages first (requirements-create.txt). Run from the AiProjects folder:
#   powershell -ExecutionPolicy Bypass -File .\install-sound-maker.ps1
$ErrorActionPreference = "Stop"
$root = $PSScriptRoot
$env:HF_HOME = Join-Path $root ".hf"
$env:HF_HUB_DISABLE_TELEMETRY = "1"
$py = Join-Path $root ".venv\Scripts\python.exe"
& $py -c "from huggingface_hub import snapshot_download; print(snapshot_download('cvssp/audioldm2', allow_patterns=['*.json','*.txt','*.model','*.safetensors']))"
if ($LASTEXITCODE -ne 0) { throw "download failed" }
& $py -c "import sys; sys.path.insert(0, r'$root\app'); import wb_sound; print(wb_sound.installed())"
Write-Host "Sound maker ready: movies now get sound effects."
