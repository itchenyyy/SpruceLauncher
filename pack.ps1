$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
if (!(Test-Path .pack\Scripts\python.exe)) {
    python -m venv .pack
    if ($LASTEXITCODE) { throw 'Failed to create virtual environment' }
}
& .pack\Scripts\python.exe -m pip install --disable-pip-version-check -r requirements.txt
if ($LASTEXITCODE) { throw 'Failed to install dependencies' }
# Avoid a Python 3.14 JIT failure during PyInstaller's bytecode analysis.
$previousJitSetting = $env:PYTHON_JIT
try {
    $env:PYTHON_JIT = '0'
    & .pack\Scripts\python.exe -m PyInstaller --noconfirm --windowed --onefile --name SpruceLauncher --icon web/spruce.ico --add-data 'web:web' --add-data 'packs:packs' --add-data 'version.txt:.' --add-data 'LICENSE:.' --add-data 'dist/THIRD_PARTY_NOTICES.txt:.' --collect-data minecraft_launcher_lib --copy-metadata minecraft-launcher-lib --hidden-import webview.platforms.edgechromium --hidden-import webview.platforms.winforms launcher.py
    if ($LASTEXITCODE) { throw 'Packaging failed' }
} finally {
    $env:PYTHON_JIT = $previousJitSetting
}
