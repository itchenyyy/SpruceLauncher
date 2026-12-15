$ErrorActionPreference = 'Stop'
$compiler = @(
    "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe"
    "$([Environment]::GetFolderPath('ProgramFilesX86'))\Inno Setup 6\ISCC.exe"
    "$env:ProgramFiles\Inno Setup 6\ISCC.exe"
    (Get-Command ISCC.exe -ErrorAction SilentlyContinue).Source
) | Where-Object { $_ -and (Test-Path -LiteralPath $_ -PathType Leaf) } | Select-Object -First 1
if (!$compiler) { throw 'Inno Setup 6 compiler not found.' }
$root = Split-Path -Parent $PSScriptRoot
if (!(Test-Path -LiteralPath "$root\dist\SpruceLauncher.exe")) { throw 'Run pack.ps1 first.' }
$signature = Get-AuthenticodeSignature -LiteralPath "$PSScriptRoot\MicrosoftEdgeWebview2Setup.exe"
if ($signature.Status -ne 'Valid' -or $signature.SignerCertificate.Subject -notmatch '^CN=Microsoft Corporation,') {
    throw 'WebView2 bootstrapper signature verification failed.'
}
Copy-Item -LiteralPath "$root\README.md" -Destination "$root\dist\README.md"
& $compiler "$PSScriptRoot\SpruceLauncher.iss"
if ($LASTEXITCODE) { throw "ISCC failed with code $LASTEXITCODE." }
& "$root\.pack\Scripts\python.exe" "$PSScriptRoot\release_manifest.py"
if ($LASTEXITCODE) { throw 'Failed to generate release metadata.' }
