$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
if (!(Test-Path .pack\Scripts\python.exe)) {
    python -m venv .pack
    if ($LASTEXITCODE) { throw 'Failed to create virtual environment' }
}
& .pack\Scripts\python.exe -m pip install --disable-pip-version-check -r requirements.txt
if ($LASTEXITCODE) { throw 'Failed to install dependencies' }
& .pack\Scripts\python.exe -m PyInstaller --noconfirm --windowed --onefile --name SpruceLauncher --icon web/spruce.ico --add-data 'web:web' --collect-data minecraft_launcher_lib --copy-metadata minecraft-launcher-lib --hidden-import webview.platforms.edgechromium --hidden-import webview.platforms.winforms launcher.py
if ($LASTEXITCODE) { throw 'Packaging failed' }
