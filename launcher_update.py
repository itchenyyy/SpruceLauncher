"""Check GitHub Releases and replace the launcher after it has exited."""
import ctypes
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from tempfile import mkdtemp, NamedTemporaryFile
import time
from urllib.parse import urlsplit
import winreg

import requests

from installer import Cancelled
from downloads import error_reason
from transfers import Transfers

VERSION = Path(__file__).with_name("version.txt").read_text(encoding="utf-8-sig").strip()
REPO = "itchenyyy/SpruceLauncher-Releases"
RELEASES = f"https://github.com/{REPO}/releases"
UNINSTALL = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\{93593A69-E8EF-4F24-B235-FC9A25BF6A17}_is1"
EXE = "SpruceLauncher.exe"
APPLY_FLAG = "--apply-launcher-update"
MAX_BYTES = 250 * 1024 * 1024


def version_tuple(version):
    if not re.fullmatch(r"(?:0|[1-9][0-9]{0,4})(?:\.(?:0|[1-9][0-9]{0,4})){2}", version):
        raise ValueError("版本号格式无效")
    return tuple(map(int, version.split(".")))


def is_installed(target):
    for view in (winreg.KEY_WOW64_64KEY, winreg.KEY_WOW64_32KEY):
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, UNINSTALL, 0, winreg.KEY_READ | view) as key:
                directory = Path(winreg.QueryValueEx(key, "InstallLocation")[0])
                if target.parent.resolve() == directory.resolve():
                    return True
        except OSError:
            continue
    return False


def release_update(release, installed, version=VERSION):
    if not isinstance(release, dict) or release.get("draft") or release.get("prerelease"):
        return None
    tag = release.get("tag_name", "")
    if not isinstance(tag, str) or not tag.startswith("v"):
        return None
    try:
        if version_tuple(tag[1:]) <= version_tuple(version):
            return None
    except ValueError:
        return None
    name = f"SpruceLauncher-Setup-{tag[1:]}-x64.exe" if installed else EXE
    url = f"{RELEASES}/download/{tag}/{name}"
    for asset in release.get("assets", []):
        if asset.get("name") != name or asset.get("state") != "uploaded":
            continue
        sha = asset.get("digest")
        size = asset.get("size")
        if (asset.get("browser_download_url") == url and isinstance(sha, str)
                and re.fullmatch(r"sha256:[0-9a-f]{64}", sha)
                and type(size) is int and 0 < size <= MAX_BYTES):
            return dict(version=tag[1:], size=size, sha=sha[7:], name=name, url=url,
                        installed=installed, release=f"{RELEASES}/tag/{tag}")
    raise ValueError("GitHub 新版本缺少适用的 Windows 文件或 SHA-256 校验值")


def check_latest(installed):
    try:
        url = f"{RELEASES}/latest/download/update.json"
        with github_file(url) as response:
            body = bytearray()
            for chunk in response.iter_content(chunk_size=8192):
                body.extend(chunk)
                if len(body) > 32768:
                    raise ValueError("GitHub 更新清单过大")
            return release_update(json.loads(body), installed)
    except requests.RequestException:
        raise ValueError("暂时无法连接 GitHub，请检查网络后重试") from None
    except (json.JSONDecodeError, UnicodeDecodeError):
        raise ValueError("GitHub 更新清单格式无效") from None


def github_file(url, headers=None, accepted=(200,), get=None):
    get = get or requests.get
    for _ in range(5):
        response = get(url, headers=headers, stream=True, timeout=(7, 20), allow_redirects=False)
        if response.is_redirect:
            url = response.headers["Location"]
            response.close()
            host = urlsplit(url)
            if host.scheme == "https" and (
                host.netloc in ("release-assets.githubusercontent.com", "objects.githubusercontent.com")
                or url.startswith(f"{RELEASES}/download/")
            ):
                continue
            raise ValueError("GitHub 下载跳转地址无效")
        if response.status_code in accepted:
            return response
        response.close()
        raise ValueError(f"GitHub 下载失败（HTTP {response.status_code}）")
    raise ValueError("GitHub 下载重定向次数过多")


def download(update, dest, report, stop, transfers=None):
    transfers = transfers or Transfers()
    with transfers.file(update["name"], update["size"]) as item:
        _download(update, dest, report, stop, transfers, item)


def _download(update, dest, report, stop, transfers, item):
    checksum = hashlib.sha256()
    total = 0
    size = update["size"]
    download_url = update["url"]
    retries = 0
    with requests.Session() as http, dest.open("xb") as stream:
        while total < size:
            if stop.is_set():
                raise Cancelled()
            end = min(total + 2 * 1024 * 1024, size) - 1
            headers = {"Range": f"bytes={total}-{end}", "Accept-Encoding": "identity"}
            try:
                with github_file(download_url, headers, (200, 206), http.get) as response:
                    if response.status_code == 206:
                        expected = f"bytes {total}-{end}/{size}"
                        if response.headers.get("Content-Range") != expected:
                            raise ValueError("GitHub 返回的文件分段与请求不符")
                    elif total:
                        raise ValueError("GitHub 未返回剩余文件分段")
                    else:
                        end = size - 1
                    if response.url:
                        download_url = str(response.url)
                    for chunk in response.iter_content(chunk_size=32 * 1024):
                        if stop.is_set():
                            raise Cancelled()
                        total += len(chunk)
                        if total > end + 1:
                            raise ValueError("更新文件大小不匹配")
                        checksum.update(chunk)
                        stream.write(chunk)
                        transfers.add(item, len(chunk))
                        report("正在下载启动器更新", total, size)
                    if total != end + 1:
                        raise requests.ConnectionError("Incomplete release asset")
                retries = 0
            except requests.RequestException as error:
                reason = "GitHub · " + error_reason(error)
                transfers.change(item, reason=reason)
                retries += 1
                if retries == 4:
                    raise ValueError(reason) from None
                download_url = update["url"]
                transfers.change(item, state=f"等待续传 {retries}/3")
                if stop.wait(retries):
                    raise Cancelled()
    transfers.change(item, state="校验中")
    if checksum.hexdigest() != update["sha"]:
        raise ValueError("更新文件 SHA-256 校验失败，请重新下载")


def prepare(update, target, home, report, stop, transfers=None):
    root = home / "launcher-updates"
    root.mkdir(parents=True, exist_ok=True)
    for old in root.glob("update-*"):
        try:
            if not old.is_symlink() and time.time() - old.stat().st_mtime > 86400:
                shutil.rmtree(old, ignore_errors=True)
        except OSError:
            continue
    stage = Path(mkdtemp(prefix="update-", dir=root))
    try:
        payload = stage / update["name"]
        download(update, payload, report, stop, transfers)
        if stop.is_set():
            raise Cancelled()
        helper = stage / "apply.exe"
        shutil.copyfile(target, helper)
        job = stage / "apply.json"
        job.write_text(json.dumps(dict(target=str(target), payload=payload.name, sha=update["sha"],
                                       installed=update["installed"], pid=os.getpid())), encoding="utf-8")
        subprocess.Popen([str(helper), APPLY_FLAG, str(job)], cwd=stage,
                         env={**os.environ, "PYINSTALLER_RESET_ENVIRONMENT": "1"},
                         creationflags=subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP)
    except Exception:
        shutil.rmtree(stage, ignore_errors=True)
        raise


def wait_for_exit(pid):
    from ctypes import wintypes
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
    kernel.OpenProcess.restype = wintypes.HANDLE
    kernel.WaitForSingleObject.argtypes = (wintypes.HANDLE, wintypes.DWORD)
    kernel.WaitForSingleObject.restype = wintypes.DWORD
    kernel.CloseHandle.argtypes = (wintypes.HANDLE,)
    proc = kernel.OpenProcess(0x00100000, False, pid)
    if not proc:
        if ctypes.get_last_error() == 87:
            return
        raise OSError("无法等待启动器退出")
    try:
        if kernel.WaitForSingleObject(proc, 45000) != 0:
            raise OSError("等待旧版启动器退出超时")
    finally:
        kernel.CloseHandle(proc)


def replace_portable(target, payload):
    # First stage the verified download on the same volume as the target.
    tmp = None
    try:
        with NamedTemporaryFile(dir=target.parent, delete=False) as stream:
            tmp = Path(stream.name)
            with payload.open("rb") as source:
                shutil.copyfileobj(source, stream)
        tmp.replace(target)
    finally:
        if tmp:
            tmp.unlink(missing_ok=True)


def wait_until_writable(target):
    for attempt in range(30):
        try:
            with target.open("r+b"):
                return
        except PermissionError:
            if attempt == 29:
                raise OSError("请关闭其他云杉启动器窗口后再更新") from None
            time.sleep(0.5)


def apply_job(job_path):
    stage = job_path.parent
    target = None
    ready_to_restart = False
    failure = None
    try:
        job = json.loads(job_path.read_text(encoding="utf-8"))
        target = Path(job["target"])
        payload = stage / job["payload"]
        if (not target.is_absolute() or not target.is_file() or payload.parent != stage
                or not payload.is_file() or target.suffix.lower() != ".exe"
                or target.resolve() == Path(sys.executable).resolve()
                or bool(job["installed"]) != is_installed(target)):
            raise ValueError("更新任务文件无效")
        with payload.open("rb") as stream:
            if hashlib.file_digest(stream, "sha256").hexdigest() != job["sha"]:
                raise ValueError("更新文件校验失败")
        wait_for_exit(job["pid"])
        wait_until_writable(target)
        ready_to_restart = True
        if job["installed"]:
            subprocess.run(
                [str(payload), "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART",
                 "/SP-", "/NOCLOSEAPPLICATIONS", f"/DIR={target.parent}",
                 f"/LOG={stage / 'install.log'}"],
                check=True, cwd=stage,
            )
        else:
            replace_portable(target, payload)
        payload.unlink(missing_ok=True)
    except Exception as exc:
        failure = str(exc)
    if ready_to_restart and target.is_file():
        try:
            subprocess.Popen([str(target)], cwd=target.parent,
                             env={**os.environ, "PYINSTALLER_RESET_ENVIRONMENT": "1"})
        except OSError as exc:
            failure = f"请从原位置重新打开启动器。{exc}"
    if failure:
        (stage / "failure.txt").write_text(failure, encoding="utf-8")
        ctypes.windll.user32.MessageBoxW(
            None, f"启动器更新失败，请重试。\n{failure}", "云杉启动器更新", 0x10,
        )
    return bool(failure)
