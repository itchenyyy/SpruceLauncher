"""Generate GitHub Release metadata from the built Windows binaries."""
import hashlib
import json
from pathlib import Path

REPO = "itchenyyy/SpruceLauncher-Releases"
root = Path(__file__).resolve().parent.parent
version = (root / "version.txt").read_text(encoding="utf-8-sig").strip()
tag = "v" + version
dest = root / "dist"
assets = []
checksums = []
for name in (f"SpruceLauncher-Setup-{version}-x64.exe", "SpruceLauncher.exe"):
    file = dest / name
    with file.open("rb") as stream:
        sha = hashlib.file_digest(stream, "sha256").hexdigest()
    checksums.append(f"{sha}  {name}\n")
    assets.append(dict(name=name, state="uploaded", size=file.stat().st_size, digest="sha256:" + sha,
                       browser_download_url=f"https://github.com/{REPO}/releases/download/{tag}/{name}"))
(dest / "update.json").write_text(json.dumps(dict(tag_name=tag, assets=assets), indent=2) + "\n",
                                 encoding="utf-8")
(dest / "SHA256SUMS.txt").write_text("".join(checksums), encoding="ascii")
