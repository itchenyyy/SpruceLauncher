"""Install Mojang clients, their assets, Java runtimes and Fabric profiles."""
import hashlib
import json
import os
import re
import shutil
import subprocess
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from tempfile import NamedTemporaryFile

import requests
from urllib.parse import unquote, urlsplit
from transfers import Transfers
from minecraft_launcher_lib._helper import get_library_path, parse_rule_list
from minecraft_launcher_lib.natives import get_natives
from minecraft_launcher_lib.runtime import _JVM_MANIFEST_URL

MANIFEST = "https://piston-meta.mojang.com/mc/game/version_manifest_v2.json"
FABRIC = "https://meta.fabricmc.net/v2/versions/loader/"
LOCAL = threading.local()


class Cancelled(Exception):
    pass


def session():
    if not hasattr(LOCAL, "http"):
        LOCAL.http = requests.Session()
        LOCAL.http.headers["User-Agent"] = "SpruceLauncher/0.3.0"
    return LOCAL.http


def checked(base, relative):
    path = (base / relative).resolve()
    if not path.is_relative_to(base.resolve()) or ":" in str(relative):
        raise ValueError(f"下载路径无效 · {relative} → {path}")
    return path


def atomic(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, delete=False) as f:
        temp = Path(f.name)
        try:
            f.write(data)
        except Exception:
            f.close()
            temp.unlink(missing_ok=True)
            raise
    try:
        temp.replace(path)
    finally:
        temp.unlink(missing_ok=True)


def save(path, obj):
    atomic(path, json.dumps(obj, ensure_ascii=False, indent=2).encode())


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def java_major(exe):
    release = exe.parent.parent / "release"
    if release.exists():
        info = release.read_text(errors="ignore")
    else:
        info = subprocess.run([str(exe), "-version"], timeout=6, capture_output=True,
                              creationflags=subprocess.CREATE_NO_WINDOW).stderr.decode(errors="ignore")
    m = re.search(r'(?:JAVA_VERSION=|version )"(?:1\.)?(\d+)', info)
    return int(m[1]) if m else 0


def find_java(root):
    paths = []
    if os.getenv("JAVA_HOME"):
        paths.append(Path(os.environ["JAVA_HOME"]) / "bin/java.exe")
    if exe := shutil.which("java.exe"):
        paths.append(Path(exe))
    for home in [root, Path(os.environ["APPDATA"]) / ".minecraft"]:
        for pattern in ["*/bin/java.exe", "*/*/*/bin/java.exe"]:
            paths.extend((home / "runtime").glob(pattern))
    for folder in ["Java", "Eclipse Adoptium", "Microsoft", "Zulu"]:
        paths.extend((Path(os.environ["ProgramFiles"]) / folder).glob("*/bin/java.exe"))
    result = {}
    for exe in paths:
        try:
            if exe.is_file() and str(exe) not in result and (major := java_major(exe)):
                result[str(exe)] = major
        except (OSError, subprocess.SubprocessError):
            continue
    return result


class Installer:
    def __init__(self, root, report, stop, transfers=None):
        self.root = root
        self.report = report
        self.stop = stop
        self.transfers = transfers or Transfers()

    def check(self):
        if self.stop.is_set():
            raise Cancelled()

    def fetch(self, url, sha1=None, *, label=None):
        if not url.startswith("https://"):
            raise ValueError("下载地址需要 HTTPS")
        name = label or unquote(urlsplit(url).path.rsplit("/", 1)[-1]) or "版本信息"
        with self.transfers.file(name) as item:
            return self._fetch(url, sha1, item)

    def _fetch(self, url, sha1, item):
        for retry in range(3):
            self.check()
            try:
                with session().get(url, stream=True, timeout=(7, 22)) as resp:
                    resp.raise_for_status()
                    data = bytearray()
                    length = resp.headers.get("Content-Length", "")
                    size = int(length) if length.isdigit() and not resp.headers.get("Content-Encoding") else None
                    self.transfers.change(item, size=size, received=0, state="下载中")
                    for chunk in resp.iter_content(32 * 1024):
                        self.check()
                        data.extend(chunk)
                        self.transfers.add(item, len(chunk))
                self.transfers.change(item, state="校验中")
                if sha1 and hashlib.sha1(data).hexdigest() != sha1:
                    raise ValueError("文件校验失败")
                return data
            except (ValueError, requests.RequestException) as e:
                if retry == 2:
                    raise RuntimeError(f"下载失败，请检查网络后重试 · {url} · {e}") from e
                self.transfers.change(item, state=f"等待重试 {retry + 1}/2")
                self.stop.wait(0.6 + retry)

    def load(self, url, sha1=None):
        return json.loads(self.fetch(url, sha1))

    def download(self, relative, spec):
        self.check()
        dest = checked(self.root, relative)
        sha = spec.get("sha1")
        if dest.is_file() and sha:
            with dest.open("rb") as f:
                if hashlib.file_digest(f, "sha1").hexdigest() == sha:
                    return
        urls = [spec["url"], *spec.get("mirrors", [])]
        for index, url in enumerate(urls):
            try:
                data = self.fetch(url, sha, label=spec.get("display") or Path(relative).name)
            except RuntimeError:
                if index == len(urls) - 1:
                    raise
            else:
                atomic(dest, data)
                return

    def batch(self, title, files):
        self.report(title, 0, len(files))
        for folder in {Path(name).parent for name in files}:
            checked(self.root, folder).mkdir(exist_ok=True, parents=True)
        with ThreadPoolExecutor(max_workers=12) as pool:
            jobs = [pool.submit(self.download, name, spec) for name, spec in files.items()]
            try:
                for n, job in enumerate(as_completed(jobs), 1):
                    job.result()
                    self.report(title, n, len(jobs))
            finally:
                for job in jobs:
                    job.cancel()
        self.check()

    def runtime(self, meta):
        component = meta["component"]
        self.report("获取 Java 运行时")
        choices = self.load(_JVM_MANIFEST_URL)["windows-x64"].get(component)
        if not choices:
            raise ValueError(f"请在设置中手动指定 Java {meta['majorVersion']}")
        spec = choices[0]["manifest"]
        index = self.load(spec["url"], spec["sha1"])
        target = f"runtime/{component}"
        files = {}
        for name, entry in index["files"].items():
            if entry["type"] == "directory":
                checked(self.root, f"{target}/{name}").mkdir(parents=True, exist_ok=True)
            elif entry["type"] == "file":
                files[f"{target}/{name}"] = entry["downloads"]["raw"]
        # Only expose the executable after the rest of the runtime is ready.
        exe = target + "/bin/java.exe"
        last = files.pop(exe)
        self.batch(f"安装 Java {meta['majorVersion']}", files)
        self.download(exe, last)
        return str(self.root / exe)

    def fabric(self, base, loader=None):
        self.report("获取 Fabric 配置")
        if loader and not re.fullmatch(r"[a-zA-Z0-9.+_-]+", loader):
            raise ValueError("Fabric 版本号无效")
        if not loader:
            versions = self.load(FABRIC + base)
            loader = next((v["loader"]["version"] for v in versions if v["loader"]["stable"]), None)
        if not loader:
            raise ValueError("该版本暂无稳定版 Fabric Loader")
        profile = self.load(f"{FABRIC}{base}/{loader}/profile/json")
        if profile["inheritsFrom"] != base or not re.fullmatch(r"[\w.+-]+", profile["id"]):
            raise ValueError("Fabric 配置无效")
        files = {}
        for lib in profile["libraries"]:
            path = Path(get_library_path(lib["name"], self.root)).relative_to(self.root).as_posix()
            url = lib["url"].rstrip("/") + "/" + path.removeprefix("libraries/")
            sha = lib.get("sha1") or self.fetch(url + ".sha1").decode().split()[0]
            files[path] = {"url": url, "sha1": sha}
        self.batch("安装 Fabric Loader", files)
        profile["jar"] = base
        return profile

    def install(self, entry, javas, fabric=False, loader=None):
        self.report("获取版本信息")
        base = entry["id"]
        meta = self.load(entry["url"], entry["sha1"])
        if meta["id"] != base or not re.fullmatch(r"[\w.+-]+", base):
            raise ValueError("版本信息无效")
        version = f"versions/{base}/{base}"
        files = {version + ".jar": meta["downloads"]["client"]}
        for lib in meta["libraries"]:
            if not parse_rule_list(lib.get("rules", []), {}):
                continue
            items = lib["downloads"]
            artifacts = [items.get("artifact")]
            if native := get_natives(lib):
                artifacts.append(items["classifiers"][native])
            for artifact in filter(None, artifacts):
                files["libraries/" + artifact["path"]] = artifact
        if log := meta.get("logging", {}).get("client"):
            files["assets/log_configs/" + log["file"]["id"]] = log["file"]
        self.batch("安装客户端与依赖库", files)
        index = meta["assetIndex"]
        idx_path = f"assets/indexes/{index['id']}.json"
        self.download(idx_path, index)
        assets = {}
        for display, item in read(self.root / idx_path)["objects"].items():
            key = item["hash"]
            path = key[:2] + "/" + key
            assets["assets/objects/" + path] = {
                "url": "https://resources.download.minecraft.net/" + path, "sha1": key, "display": display}
        self.batch("安装游戏资源", assets)
        java = meta.get("javaVersion")
        if java and java["majorVersion"] not in javas.values():
            self.runtime(java)
        self.check()
        save(checked(self.root, version + ".json"), meta)
        if fabric:
            profile = self.fabric(base, loader)
            self.check()
            name = profile["id"]
            save(checked(self.root, f"versions/{name}/{name}.json"), profile)
            return name
        return base
