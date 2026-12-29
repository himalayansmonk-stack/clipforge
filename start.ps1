$checkOnly = $args -contains '--check'
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
if (-not (Get-Command python -ErrorAction SilentlyContinue)) {
    throw 'Install Python 3.12 or newer, then run this launcher again.'
}
python -B -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 12) else 1)"
if ($LASTEXITCODE -ne 0) {
    throw 'ClipForge requires Python 3.12 or newer.'
}
foreach ($tool in @('ffmpeg', 'ffprobe')) {
    if (-not (Get-Command $tool -ErrorAction SilentlyContinue)) {
        throw "Missing $tool. Install FFmpeg and FFprobe and add their bin directory to PATH."
    }
}
if (-not (Get-Command node -ErrorAction SilentlyContinue)) {
    throw 'Install Node.js for YouTube link import, then run this launcher again.'
}
python -B -c "import importlib.util, server; raise SystemExit(0 if importlib.util.find_spec('yt_dlp') else 1)"
if ($LASTEXITCODE -ne 0) {
    throw 'Install YouTube import dependencies with: python -m pip install -r requirements.txt'
}
if ($checkOnly) {
    Write-Host 'Ready: Python 3.12+, FFmpeg, FFprobe, Node.js and YouTube import dependencies found.'
    return
}
Write-Host 'Starting ClipForge. Open http://127.0.0.1:8787 in your browser.'
python -B server.py
