"""Install Mojang clients, their assets, Java runtimes and Fabric profiles."""
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from tempfile import NamedTemporaryFile
from time import monotonic

import requests
from urllib.parse import unquote, urlsplit
from transfers import Transfers
from downloads import DownloadError, cache_lock, error_reason, matches, mirror, receive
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
            if hasattr(data, "read"):
                shutil.copyfileobj(data, f)
            else:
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
    def __init__(self, root, report, stop, transfers=None, *, cache=None):
        self.root = root
        self.report = report
        self.stop = stop
        self.transfers = transfers or Transfers()
        self.cache = cache if cache is not None else root / ".spruce-downloads"
        self.mirror_retry_at = 0

    def check(self):
        if self.stop.is_set():
            raise Cancelled()

    def fetch(self, url, sha1=None, *, label=None, parse=None):
        name = label or unquote(urlsplit(url).path.rsplit("/", 1)[-1]) or "版本信息"
        with self.transfers.file(name) as item:
            if sha1:
                data = self._cached([url], sha1, item, lambda stream: stream.read())
                return parse(data) if parse else data
            # Unhashed JSON can fall back to a documented mirror. Checksums
            # themselves come from the original server.
            return self._attempt([url], item, parse=parse)

    def _attempt(self, urls, item, partial=None, sha1=None, parse=None):
        alternative = mirror(urls[0]) if partial is not None or parse else None
        sources = list(dict.fromkeys([*urls, *([alternative] if alternative else [])]))
        for url in sources:
            if urlsplit(url).scheme != "https":
                raise ValueError("下载地址需要 HTTPS")
        failures = {}
        unavailable = set()

        def update(**fields):
            self.transfers.change(item, **fields)

        for attempt in range(3):
            if partial is not None and alternative and monotonic() >= self.mirror_retry_at:
                ordered = [alternative, *(url for url in sources if url != alternative)]
            else:
                ordered = sources
            for url in ordered:
                if url in unavailable:
                    continue
                self.check()
                host = urlsplit(url).hostname
                update(source=host, state="切换下载源" if failures else "正在连接")
                try:
                    if partial:
                        partial.touch(exist_ok=True)
                    with (partial.open("r+b") if partial else io.BytesIO()) as stream:
                        stream.seek(0, 2)
                        complete = receive(session(), url, stream, update, self.check, self.transfers, item)
                        if not complete:
                            raise ValueError("服务器只返回了部分剩余数据")
                        self.check()
                        if partial:
                            update(state="校验中")
                            stream.seek(0)
                            if hashlib.file_digest(stream, "sha1").hexdigest() != sha1:
                                stream.seek(0)
                                stream.truncate()
                                raise ValueError("文件 SHA-1 校验失败，已重置进度")
                            return
                        data = stream.getvalue()
                        return parse(data) if parse else data
                except (ValueError, requests.RequestException) as error:
                    code = error.response.status_code if isinstance(error, requests.HTTPError) and error.response is not None else None
                    if code in (400, 401, 403, 404, 410):
                        unavailable.add(url)
                    if url == alternative and isinstance(error, (requests.ConnectionError, requests.Timeout, requests.HTTPError)):
                        self.mirror_retry_at = monotonic() + 30
                    reason = "服务器没有返回有效的 JSON" if isinstance(error, (json.JSONDecodeError, UnicodeDecodeError)) else error_reason(error)
                    failures[url] = f"{host} · {reason}"
                    update(reason=failures[url])
            if len(unavailable) == len(sources) or attempt == 2:
                break
            update(state=f"等待重试 {attempt + 1}/2")
            self.stop.wait(0.6 * 2**attempt)
        self.check()
        reason = "；".join(dict.fromkeys(failures.values()))
        update(reason=reason)
        raise DownloadError(reason)

    def _cached(self, urls, sha1, item, consume):
        if not re.fullmatch(r"[a-fA-F0-9]{40}", sha1):
            raise ValueError("文件缺少有效的 SHA-1 校验值")
        sha1 = sha1.lower()
        folder = self.cache / sha1[:2]
        folder.mkdir(parents=True, exist_ok=True)
        blob = folder / sha1
        part = blob.with_suffix(".part")
        with cache_lock(folder, sha1, self.stop, self.check):
            if matches(blob, sha1):
                size = blob.stat().st_size
                self.transfers.change(item, state="使用缓存", size=size, received=size)
            else:
                blob.unlink(missing_ok=True)
                if not matches(part, sha1):
                    self._attempt(urls, item, part, sha1)
                part.replace(blob)
            self.check()
            with blob.open("rb") as source:
                return consume(source)

    def load(self, url, sha1=None):
        return self.fetch(url, sha1, parse=json.loads)

    def download(self, relative, spec):
        self.check()
        dest = checked(self.root, relative)
        sha = spec.get("sha1")
        if sha and matches(dest, sha.lower()):
            return
        urls = [spec["url"], *spec.get("mirrors", [])]
        name = spec.get("display") or Path(relative).name
        with self.transfers.file(name) as item:
            if sha:
                self._cached(urls, sha, item, lambda stream: atomic(dest, stream))
            else:
                atomic(dest, self._attempt(urls, item))

    def batch(self, title, files):
        self.report(title, 0, len(files))
        for folder in {Path(name).parent for name in files}:
            checked(self.root, folder).mkdir(exist_ok=True, parents=True)
        failures = []
        with ThreadPoolExecutor(max_workers=8) as pool:
            jobs = {pool.submit(self.download, name, spec): (name, spec) for name, spec in files.items()}
            try:
                for n, job in enumerate(as_completed(jobs), 1):
                    self.check()
                    try:
                        job.result()
                    except (DownloadError, OSError) as error:
                        name, spec = jobs[job]
                        failures.append(f"{spec.get('display') or name} — {error_reason(error)}")
                    self.report(title, n, len(jobs))
            finally:
                for job in jobs:
                    job.cancel()
        self.check()
        if failures:
            raise DownloadError(f"{len(failures)} 个文件下载失败。重试时将复用已缓存的文件。\n" +
                                "\n".join(failures))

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
