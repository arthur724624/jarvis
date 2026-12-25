param([switch]$CheckOnly)
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
$env:UV_PYTHON_INSTALL_DIR = Join-Path $PSScriptRoot '.local-ai\python'
$env:UV_CACHE_DIR = Join-Path $PSScriptRoot '.local-ai\uv-cache'
$python = Join-Path $PSScriptRoot '.local-ai\voice\Scripts\python.exe'
$models = Join-Path $PSScriptRoot '.local-ai\voice-models'

if (-not $CheckOnly) {
    if (-not (Get-Command uv -ErrorAction SilentlyContinue)) { throw 'Install uv first.' }
    if (-not (Test-Path -LiteralPath $python)) {
        uv venv --python 3.12 .local-ai/voice
        if ($LASTEXITCODE) { throw 'Could not create the local Python environment.' }
    }
    uv pip install --python $python -r voice-requirements.txt
    if ($LASTEXITCODE) { throw 'Could not install voice dependencies.' }
    New-Item -ItemType Directory -Force -Path "$models\whisper" | Out-Null
}
function Get-JarvisVoiceModel($file, $hash) {
    $target = Join-Path $models $file
    if (Test-Path -LiteralPath $target) {
        if ((Get-FileHash -LiteralPath $target -Algorithm SHA256).Hash -ne $hash) {
            throw "Unexpected file at $target. Check it manually before reinstalling."
        }
        return
    }
    if ($CheckOnly) { throw "Missing $file" }
    $url = if ($file -eq 'campplus.onnx') {
        'https://github.com/k2-fsa/sherpa-onnx/releases/download/speaker-recongition-models/3dspeaker_speech_campplus_sv_zh_en_16k-common_advanced.onnx'
    } elseif ($file.StartsWith('whisper/')) {
        'https://huggingface.co/Systran/faster-whisper-base/resolve/main/' + [IO.Path]::GetFileName($file)
    } else {
        'https://github.com/dscripka/openWakeWord/releases/download/v0.5.1/' + $file
    }
    $temp = $target + '.' + [guid]::NewGuid().ToString('N') + '.part'
    try {
        curl.exe -fLsS --retry 2 --max-time 600 $url -o $temp
        if ($LASTEXITCODE -or (Get-FileHash -LiteralPath $temp -Algorithm SHA256).Hash -ne $hash) {
            throw "Download or SHA256 check failed for $file"
        }
        Move-Item -LiteralPath $temp -Destination $target
    } finally {
        if (Test-Path -LiteralPath $temp) { Remove-Item -LiteralPath $temp -Force }
    }
}
Get-JarvisVoiceModel 'embedding_model.onnx' '70D164290C1D095D1D4EE149BC5E00543250A7316B59F31D056CFF7BD3075C1F'
Get-JarvisVoiceModel 'hey_jarvis_v0.1.onnx' '94A13CFE60075B132F6A472E7E462E8123EE70861BC3FB58434A73712EE0D2CB'
Get-JarvisVoiceModel 'melspectrogram.onnx' 'BA2B0E0F8B7B875369A2C89CB13360FF53BAC436F2895CCED9F479FA65EB176F'
Get-JarvisVoiceModel 'whisper/config.json' '56A6D8110D311F19C8F0471E562832C7527F146B567275BFCA59FCF7C184DA9A'
Get-JarvisVoiceModel 'whisper/model.bin' 'D01C3014881C9C6F3133C182F3D2887EB6CA1C789A7538C5C007196857A0A6A9'
Get-JarvisVoiceModel 'whisper/tokenizer.json' 'FB7B63191E9BB045082C79FD742A3106A12C99513AB30DF4A0D47FA6CB6FD0AB'
Get-JarvisVoiceModel 'whisper/vocabulary.txt' '34CE3FE1C5041027B3F8D42912270993F986DBC4BB34CF27F951E34A1E453913'
Get-JarvisVoiceModel 'campplus.onnx' '53CAB20BA8F2EB2F6E2D89ECC18E88EF3222169B61B4419CBC13666744A4574B'
& $python -B voice_worker.py --check
if ($LASTEXITCODE) { throw 'Voice self-test failed.' }
