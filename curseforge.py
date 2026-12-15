"""CurseForge API adapter. API credentials are sent only to the fixed API origin."""
import ctypes
from ctypes import wintypes
import os
import re
from urllib.parse import urlsplit

import requests

from content import mod_context, safe_path
from installer import atomic, session

LOADERS = {"forge":1, "fabric":4, "quilt":5, "neoforge":6}
CATEGORIES = {"adventure":422, "decoration":424, "equipment":434, "food":436,
              "library":421, "magic":419, "technology":412, "worldgen":406,
              "storage":420, "optimization":6814, "utility":5191, "mobs":411}
SORT = {"downloads":6, "follows":2, "updated":3, "newest":11}


class Blob(ctypes.Structure):
    _fields_ = [("size", wintypes.DWORD), ("data", ctypes.c_void_p)]


def protect(raw, decrypt=False):
    buffer = ctypes.create_string_buffer(raw)
    data = Blob(len(raw), ctypes.addressof(buffer))
    output = Blob()
    crypt = ctypes.windll.crypt32
    func = crypt.CryptUnprotectData if decrypt else crypt.CryptProtectData
    if not func(ctypes.byref(data), None, None, None, None, 1, ctypes.byref(output)):
        raise ValueError("无法访问本机加密的密钥，请重新配置")
    try:
        return ctypes.string_at(output.data, output.size)
    finally:
        ctypes.windll.kernel32.LocalFree(ctypes.c_void_p(output.data))


def get_key(home):
    path = home / "curseforge.bin"
    if path.exists():
        try:
            return protect(path.read_bytes(), True).decode()
        except (ValueError, OSError):
            pass
    return os.getenv("CURSEFORGE_API_KEY", "").strip()


def save_key(home, value):
    path = home / "curseforge.bin"
    if not value:
        path.unlink(missing_ok=True)
        return
    if not re.fullmatch(r"[!-~]{8,256}", value):
        raise ValueError("密钥格式不正确")
    CurseForge(value).get("games/432")
    atomic(path, protect(value.encode()))


def numeric(value):
    if not re.fullmatch(r"[0-9]{1,14}", str(value)):
        raise ValueError("CurseForge 编号无效")
    return int(value)


def available(mod):
    return (mod.get("isAvailable", True) and mod.get("allowModDistribution") is not False
            and mod.get("gameId", 432) == 432 and mod.get("classId", 6) == 6)


class CurseForge:
    def __init__(self, key):
        self.key = key

    def get(self, route, **params):
        if not self.key:
            raise ValueError("请先配置 CurseForge API 密钥")
        try:
            res = session().get("https://api.curseforge.com/v1/" + route, params=params,
                                headers={"x-api-key": self.key}, allow_redirects=False, timeout=(5, 15))
            if res.status_code in (401,403):
                raise ValueError("CurseForge 密钥无效或未授权")
            if res.status_code != 200:
                raise ValueError(f"CurseForge 请求失败（HTTP {res.status_code}）")
            return res.json()
        except requests.RequestException:
            raise ValueError("CurseForge 连接失败，请稍后再试") from None

    def search(self, query, offset, size, game, loader, category, sort):
        if offset >= 10000:
            return [], None
        params = dict(gameId=432, classId=6, searchFilter=query, index=offset,
                      pageSize=min(size, 10000-offset), sortOrder="desc")
        if sort in SORT:
            params["sortField"] = SORT[sort]
        if game:
            params["gameVersion"] = game
        if loader:
            if not game:
                raise ValueError("CurseForge 按加载器筛选时还需指定游戏版本")
            params["modLoaderType"] = LOADERS[loader]
        if category:
            params["categoryId"] = CATEGORIES[category]
        result = self.get("mods/search", **params)
        rows = [dict(title=m["name"], slug=m["slug"], description=m["summary"],
                     project_id=str(m["id"]), icon_url=(m.get("logo") or {}).get("url"),
                     downloads=m["downloadCount"], date_modified=m.get("dateModified",""),
                     date_created=m.get("dateCreated",""),
                     author=", ".join(a["name"] for a in m["authors"]), permitted=available(m))
                for m in result["data"]]
        return rows, result["pagination"]["totalCount"]

    def project(self, pid):
        return self.get(f"mods/{numeric(pid)}")["data"]

    def versions(self, pid, game, loader, page=0):
        params = dict(pageSize=50, index=page*50)
        if game:
            params["gameVersion"] = game
            if loader:
                params["modLoaderType"] = LOADERS[loader]
        r = self.get(f"mods/{numeric(pid)}/files", **params)
        return r["data"], r["pagination"]["totalCount"]

    def plan(self, job, info, project, exact=None):
        game, loader = mod_context(info)
        selected, files = {}, {}

        def resolve(pid, pinned=None):
            job.check()
            pid = numeric(pid)
            if pid in selected:
                if pinned and numeric(pinned) != selected[pid]:
                    raise ValueError("依赖版本冲突")
                return
            if len(selected) >= 60:
                raise ValueError("依赖数量过多")
            mod = self.project(pid)
            if not available(mod):
                raise ValueError(mod["name"] + " 暂不允许第三方下载")
            items, _ = self.versions(pid, game, loader)
            if pinned:
                fid = numeric(pinned)
                item = next((f for f in items if f["id"] == fid), None)
                if not item:
                    item = self.get(f"mods/{pid}/files/{fid}")["data"]
                    tags = [t.lower() for t in item["gameVersions"]]
                    if loader not in tags or game not in tags:
                        raise ValueError("所选文件与实例不兼容")
            else:
                item = next((f for f in items if f["releaseType"] == 1), items[0] if items else None)
            if not item or not item.get("isAvailable",True) or item["modId"] != pid:
                raise ValueError(mod["name"] + " 没有可用的兼容文件")
            url = item.get("downloadUrl") or ""
            u = urlsplit(url)
            digest = next((h["value"] for h in item["hashes"] if h["algo"] == 1), "")
            if (u.scheme != "https" or not (u.hostname or "").endswith((".forgecdn.net", ".curseforge.com"))
                    or not re.fullmatch("[a-fA-F0-9]{40}",digest)):
                raise ValueError(mod["name"] + " 未提供可校验的第三方下载链接")
            name = safe_path(item["fileName"])
            if "/" in name or not name.lower().endswith(".jar") or name in files:
                raise ValueError("模组文件名无效或重复")
            selected[pid] = item["id"]
            files[name] = dict(url=url, sha1=digest.lower(), cf=pid, date=item["fileDate"],
                               title=mod["name"], version_label=item["displayName"])
            for dep in item.get("dependencies", []):
                if dep["relationType"] == 3:
                    resolve(dep["modId"])
        resolve(project, exact)
        return files
