"""Download sources, resumable HTTP transfers and verified file caching."""
import hashlib
import os
import re
from contextlib import contextmanager
from urllib.parse import urlsplit

import requests

BMCLAPI = "https://bmclapi2.bangbang93.com"
MIRRORS = {
    "piston-meta.mojang.com": "",
    "piston-data.mojang.com": "",
    "launchermeta.mojang.com": "",
    "launcher.mojang.com": "",
    "resources.download.minecraft.net": "/assets",
    "libraries.minecraft.net": "/maven",
    "maven.fabricmc.net": "/maven",
    "maven.minecraftforge.net": "/maven",
    "meta.fabricmc.net": "/fabric-meta",
}


def mirror(url):
    parsed = urlsplit(url)
    prefix = MIRRORS.get(parsed.netloc)
    path = parsed.path
    if parsed.netloc == "maven.neoforged.net" and path.startswith("/releases/net/neoforged/"):
        prefix, path = "/maven", path.removeprefix("/releases")
    if parsed.scheme == "https" and prefix is not None and not parsed.query:
        return BMCLAPI + prefix + path
    return None


def error_reason(error):
    if isinstance(error, requests.HTTPError) and error.response is not None:
        code = error.response.status_code
        hint = {403: "服务器拒绝访问", 404: "文件不存在", 429: "服务器限流"}.get(code)
        return f"HTTP {code}" + (f" · {hint}" if hint else "")
    if isinstance(error, requests.exceptions.SSLError):
        return "TLS 证书验证或握手失败"
    if isinstance(error, requests.Timeout):
        return "连接或读取超时"
    if isinstance(error, requests.exceptions.ChunkedEncodingError):
        return "传输中断，服务器提前关闭连接"
    if isinstance(error, requests.ConnectionError):
        if "timed out" in str(error).lower():
            return "读取超时"
        if "getaddrinfo" in str(error).lower() or "name resolution" in str(error).lower():
            return "无法解析服务器域名"
        return "无法连接服务器或连接已中断"
    if isinstance(error, requests.RequestException):
        return "HTTP 请求失败"
    if isinstance(error, OSError):
        return "无法写入文件" + (f" · 系统错误 {error.winerror}" if getattr(error, "winerror", None) else
                                 f" · 系统错误 {error.errno}" if error.errno else "")
    return str(error)


class DownloadError(RuntimeError):
    pass


@contextmanager
def cache_lock(folder, digest, stop, check):
    # The OS releases these locks if a launcher exits during a download.
    with (folder / (digest[:2] + ".lock")).open("ab") as handle:
        if os.name == "nt":
            import msvcrt

            def lock():
                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl

            def lock():
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        while True:
            check()
            try:
                lock()
                break
            except OSError as error:
                if error.errno not in (11, 13, 35, 36):
                    raise
                stop.wait(.15)
        yield


def matches(path, sha1):
    if not path.is_file():
        return False
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha1").hexdigest() == sha1


def receive(http, url, stream, update, check, transfers, item):
    """Append only validated ranges. A 200 response replaces any partial file."""
    offset = stream.tell()
    headers = {"Accept-Encoding": "identity"}
    if offset:
        headers["Range"] = f"bytes={offset}-"
    with http.get(url, headers=headers, stream=True, timeout=(6, 18)) as response:
        if response.status_code == 416 and offset:
            stream.seek(0)
            stream.truncate()
            raise ValueError("服务器拒绝续传范围，已重置进度")
        response.raise_for_status()
        length = response.headers.get("Content-Length", "")
        length = int(length) if length.isdigit() else None
        encoding = response.headers.get("Content-Encoding", "identity").lower()
        if response.status_code == 206:
            match = re.fullmatch(r"bytes (\d+)-(\d+)/(\d+)", response.headers.get("Content-Range", ""))
            if not match:
                raise ValueError("服务器返回的续传范围无效")
            start, end, total = map(int, match.groups())
            if (not offset or start != offset or not start <= end < total or
                    encoding != "identity" or (length is not None and length != end - start + 1)):
                raise ValueError("服务器返回的续传范围不匹配")
            expected = end + 1
        else:
            stream.seek(0)
            stream.truncate()
            offset = 0
            total = expected = length if encoding == "identity" else None
        update(size=total, received=offset, state="下载中")
        for chunk in response.iter_content(64 * 1024):
            check()
            if expected is not None and stream.tell() + len(chunk) > expected:
                stream.seek(offset)
                stream.truncate()
                raise ValueError("服务器返回的数据超出声明长度")
            stream.write(chunk)
            transfers.add(item, len(chunk))
        if expected is not None and stream.tell() != expected:
            raise ValueError("传输提前结束，文件长度不足")
        return total is None or stream.tell() == total
