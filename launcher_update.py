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

VERSION = Path(__file__).with_name("version.txt").read_text(encoding="utf-8-sig").strip()
REPO = "itchenyyy/SpruceLauncher-Releases"
API = f"https://api.github.com/repos/{REPO}/releases/latest"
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
        response = requests.get(API, headers={"Accept": "application/vnd.github+json"},
                                timeout=(6, 12), allow_redirects=False)
        if response.status_code in (403, 429):
            raise ValueError("GitHub 暂时限制更新请求，请稍后重试")
        if response.status_code == 404:
            raise ValueError("找不到 GitHub 更新源，请稍后重试")
        if response.status_code != 200:
            raise ValueError(f"GitHub 更新检查失败（HTTP {response.status_code}）")
        return release_update(response.json(), installed)
    except requests.RequestException:
        raise ValueError("暂时无法连接 GitHub，请检查网络后重试") from None


def download(update, dest, report, stop):
    checksum = hashlib.sha256()
    total = 0
    try:
        url = update["url"]
        for _ in range(5):
            with requests.get(url, stream=True, timeout=(7, 20), allow_redirects=False) as response:
                if response.is_redirect:
                    url = response.headers["Location"]
                    host = urlsplit(url)
                    if host.scheme != "https" or host.netloc not in (
                        "release-assets.githubusercontent.com", "objects.githubusercontent.com",
                    ):
                        raise ValueError("GitHub 下载跳转地址无效")
                    continue
                if response.status_code != 200:
                    raise ValueError(f"下载更新失败（HTTP {response.status_code}）")
                with dest.open("xb") as stream:
                    for chunk in response.iter_content(chunk_size=256 * 1024):
                        if stop.is_set():
                            raise Cancelled()
                        total += len(chunk)
                        if total > update["size"]:
                            raise ValueError("更新文件大小不匹配")
                        checksum.update(chunk)
                        stream.write(chunk)
                        report("正在下载启动器更新", total // 1024, (update["size"] + 1023) // 1024)
                break
        if total != update["size"] or checksum.hexdigest() != update["sha"]:
            raise ValueError("更新文件 SHA-256 校验失败，请重新下载")
    except requests.RequestException:
        raise ValueError("GitHub 下载中断，请检查网络后重试") from None


def prepare(update, target, home, report, stop):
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
        download(update, payload, report, stop)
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
