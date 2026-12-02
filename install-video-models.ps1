# Installs the two bigger video models for AI Workbench's movies, into a separate model folder
# (default D:\AI\hf, because together they are ~135 GB). Both run on this PC, nothing goes online.
#   - Wan 2.2 TI2V-5B (Wan-AI/Wan2.2-TI2V-5B-Diffusers, Apache 2.0), ~34 GB: lifelike motion, 720p
#   - LTX-2 19B (Lightricks/LTX-2, LTX-2 Community License), ~100 GB: video AND its sound in one go,
#     with mouths that move with the words; diffusers folders + the 8-step distilled LoRA. Its text encoder
#     is Gemma 3 12B (~49 GB of it).
# Run from the AiProjects folder:
#   powershell -ExecutionPolicy Bypass -File .\install-video-models.ps1 [-Folder D:\AI\hf] [-Only wan|ltx2]
param([string]$Folder = "D:\AI\hf", [string]$Only = "")
$ErrorActionPreference = "Stop"
$root = $PSScriptRoot
$env:HF_HUB_DISABLE_TELEMETRY = "1"
New-Item -ItemType Directory -Force $Folder | Out-Null
$py = Join-Path $root ".venv\Scripts\python.exe"
if ($Only -ne "ltx2") {
    Write-Host "Wan 2.2 TI2V-5B (~34 GB)..."
    & $py -c "from huggingface_hub import snapshot_download as d; print(d('Wan-AI/Wan2.2-TI2V-5B-Diffusers', cache_dir=r'$Folder', allow_patterns=['*.json','*.txt','*.model','tokenizer/*','*.safetensors']))"
    if ($LASTEXITCODE -ne 0) { throw "Wan download failed" }
}
if ($Only -ne "wan") {
    Write-Host "LTX-2 19B (~100 GB)..."
    & $py -c "from huggingface_hub import snapshot_download as d; print(d('Lightricks/LTX-2', cache_dir=r'$Folder', allow_patterns=['model_index.json','*/config.json','*/*.json','tokenizer/*','transformer/*','text_encoder/model-*','text_encoder/*.json','connectors/*','vae/*','audio_vae/*','vocoder/*','scheduler/*','latent_upsampler/*','ltx-2-19b-distilled-lora-384.safetensors']))"
    if ($LASTEXITCODE -ne 0) { throw "LTX-2 download failed" }
}
Write-Host "Done. Set the folder in Settings -> Folders -> Video models if it isn't $Folder."
