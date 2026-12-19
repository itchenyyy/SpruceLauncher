"""Modrinth client and isolated pack imports."""
import hashlib
import json
import os
import re
import tempfile
import uuid
import zipfile
import requests
from pathlib import Path
from urllib.parse import urlencode, urlsplit

from installer import Installer, atomic, checked, save

API = "https://api.modrinth.com/v2/"
ROOTS = {"mods", "config", "defaultconfigs", "resourcepacks", "shaderpacks", "kubejs",
         "scripts", "datapacks", "patchouli_books", "global_packs", "saves", "journeymap",
         "fancymenu", "resources", "schematics", "local", "emi", "xaeroworldmap", "xaerominimap",
         "hotai", "minemenu"}
SINGLES = {"options.txt", "servers.dat", "optionsof.txt", "optionsshaders.txt", "icon.png",
           "trashslotsavestate.json"}


def mod_context(info):
    if not info or info["kind"] not in ("Fabric", "Forge", "NeoForge"):
        raise ValueError("请先选择 Fabric、Forge 或 NeoForge 实例")
    return info["base"], info["kind"].lower()


def safe_path(value):
    if not isinstance(value, str):
        raise ValueError("包内路径类型错误")
    parts = value.replace("\\", "/").split("/")
    for part in parts:
        if (not part or part.endswith((" ", ".")) or os.path.isreserved(part)
                or re.search(r'[\x00-\x1f:<>|"?*]', part)):
            raise ValueError("不安全的包内路径 " + value)
    return "/".join(parts)


def file_spec(file, *, pack=False):
    hosts = ["cdn.modrinth.com"]
    if pack:
        hosts.extend(["mediafilez.forgecdn.net", "edge.forgecdn.net"])
    mirrors = {}
    for url in file["downloads"]:
        parsed = urlsplit(url)
        if parsed.scheme == "https" and parsed.netloc in hosts:
            mirrors.setdefault(parsed.netloc, url)
    urls = [mirrors[host] for host in hosts if host in mirrors]
    sha = file.get("hashes", {}).get("sha1", "")
    if not urls:
        raise ValueError("不支持此文件的下载来源 · " + file.get("path", ""))
    if not re.fullmatch("[0-9a-fA-F]{40}", sha):
        raise ValueError("缺少有效的 SHA-1 校验值 · " + file.get("path", ""))
    spec = dict(url=urls[0], sha1=sha.lower())
    if len(urls) > 1:
        spec["mirrors"] = urls[1:]
    return spec


def mod_plan(job, info, project, version=None):
    game, loader = mod_context(info)
    filters = urlencode(dict(game_versions=json.dumps([game]), loaders=json.dumps([loader])))
    selected = {}
    files = {}

    def resolve(pid, exact=None):
        job.check()
        if not re.fullmatch("[A-Za-z0-9_-]+", pid or exact or ""):
            raise ValueError("模组项目无效")
        if pid in selected:
            if exact and selected[pid] != exact:
                raise ValueError("模组依赖版本发生冲突")
            return
        if len(selected) >= 60:
            raise ValueError("依赖数量过多")
        if exact:
            if not re.fullmatch("[A-Za-z0-9]+", exact):
                raise ValueError("依赖版本无效")
            ver = job.load(API + "version/" + exact)
            if pid and ver["project_id"] != pid:
                raise ValueError("所选版本不属于当前模组")
        else:
            versions = job.load(API + f"project/{pid}/version?" + filters)
            if not versions:
                raise ValueError(f"{pid} 没有兼容版本")
            ver = next((v for v in versions if v["version_type"] == "release"), versions[0])
        if game not in ver["game_versions"] or loader not in ver["loaders"] or ver.get("environment")=="server_only":
            raise ValueError("依赖不兼容 " + ver["name"])
        pid = ver["project_id"]
        if pid in selected:
            if ver["id"] != selected[pid]:
                raise ValueError("模组依赖版本发生冲突")
            return
        selected[pid] = ver["id"]
        file = next((f for f in ver["files"] if f["primary"]), ver["files"][0])
        name = safe_path(file["filename"])
        if "/" in name or not name.lower().endswith(".jar") or name in files:
            raise ValueError("无效或重复的模组文件 " + name)
        files[name] = dict(file_spec(dict(downloads=[file["url"]], hashes=file["hashes"])),
                           project_id=pid, version_label=ver.get("version_number") or ver.get("name", ""))
        for dep in ver["dependencies"]:
            if dep["dependency_type"] == "required":
                resolve(dep.get("project_id"), dep.get("version_id"))
    resolve(project, version)
    return files


def mod_file_status(folder, name, spec, replacing=None):
    dest = checked(folder, name)
    if dest.with_name(name + ".disabled").exists():
        return "disabled"
    if not dest.exists() or name == replacing:
        return "download"
    if dest.is_file():
        with dest.open("rb") as stream:
            if hashlib.file_digest(stream, "sha1").hexdigest() == spec["sha1"]:
                return "installed"
    return "conflict"


def mod_preview(job, folder, files, replacing=None):
    ids = [spec["project_id"] for spec in files.values() if "project_id" in spec]
    titles = {}
    if ids:
        try:
            projects = job.load(API + "projects?" + urlencode(dict(ids=json.dumps(ids))))
            titles = {project["id"]: project["title"] for project in projects}
        except (RuntimeError, ValueError, TypeError, KeyError):
            # Filenames still identify the exact files when project titles are unavailable.
            pass
    rows = []
    for name, spec in files.items():
        job.check()
        rows.append(dict(file=name, title=spec.get("title") or titles.get(spec.get("project_id")) or name,
                         version=spec.get("version_label", ""),
                         status=mod_file_status(folder, name, spec, replacing[0] if replacing else None)))
    return dict(main=rows[0], dependencies=rows[1:])


def add_mods(job, folder, files, replacing=None):
    folder.mkdir(parents=True, exist_ok=True)
    old = None
    if replacing:
        name, sha = replacing
        if "/" in safe_path(name) or not name.lower().endswith(".jar"):
            raise ValueError("旧模组文件名无效")
        old = checked(folder, name)
        if (folder / name).is_symlink() or not old.is_file():
            raise ValueError("旧模组已更改，请重新检查")
    new = {}
    for name, spec in files.items():
        job.check()
        status = mod_file_status(folder, name, spec, replacing[0] if replacing else None)
        if status == "disabled":
            raise ValueError("请先在模组管理中启用 " + name)
        if status == "conflict":
            raise ValueError("同名文件已存在，未覆盖 " + name)
        if status == "download":
            new[name] = spec
    with tempfile.TemporaryDirectory(dir=folder) as tmp:
        Installer(Path(tmp), job.report, job.stop, job.transfers, cache=job.cache).batch("下载模组与依赖", new)
        ids = {}
        for path in list(folder.glob("*.jar")) + [Path(tmp) / n for n in new]:
            job.check()
            if path == old:
                continue
            for key in mod_ids(path):
                if key in ids and path.parent == Path(tmp):
                    raise ValueError(f"{path.name} 与已有的 {ids[key]} 重复，请先检查模组目录")
                ids[key] = path.name
        moved, backup = [], None
        if old:
            with old.open("rb") as stream:
                if hashlib.file_digest(stream, "sha1").hexdigest() != sha:
                    raise ValueError("旧模组内容已改变，请重新检查")
            dest = checked(folder.parent, "spruce-backups/" + uuid.uuid4().hex + "/" + old.name)
            dest.parent.mkdir(parents=True)
            old.rename(dest)
            backup = dest
        try:
            for name in new:
                dest = checked(folder, name)
                (Path(tmp) / name).rename(dest)
                moved.append(dest)
        except OSError:
            for path in moved:
                path.unlink(missing_ok=True)
            if backup:
                backup.rename(old)
            raise


def mod_ids(path):
    import tomllib
    try:
        with zipfile.ZipFile(path) as jar:
            for key in ("fabric.mod.json", "META-INF/neoforge.mods.toml", "META-INF/mods.toml"):
                if key not in jar.namelist() or jar.getinfo(key).file_size > 1024**2:
                    continue
                raw = jar.read(key)
                if key.endswith(".json"):
                    return [str(json.loads(raw)["id"])]
                return [str(v["modId"]) for v in tomllib.loads(raw.decode("utf-8-sig"))["mods"]]
    except (OSError, zipfile.BadZipFile, ValueError, KeyError, TypeError):
        pass
    return []


def pack_entry(path):
    path = safe_path(path)
    root = path.split("/")[0].lower()
    if root not in ROOTS and path.lower() not in SINGLES:
        return None
    if Path(path).suffix.lower() in {".exe", ".bat", ".cmd", ".ps1", ".lnk", ".com", ".scr", ".msi"}:
        raise ValueError("整合包包含不支持的可执行文件 " + path)
    return path


def curseforge_manifest(manifest):
    if manifest.get("manifestType") != "minecraftModpack" or manifest.get("manifestVersion") != 1:
        raise ValueError("仅支持 CurseForge Minecraft 整合包清单版本 1")
    minecraft = manifest["minecraft"]
    base = minecraft["version"]
    loaders = minecraft["modLoaders"]
    primary = [item for item in loaders if item.get("primary") is True]
    if not primary and len(loaders) == 1:
        primary = loaders
    if len(primary) != 1 or not re.fullmatch(r"[\w.+-]+", base):
        raise ValueError("CurseForge 清单缺少有效的游戏版本或主加载器")
    match = re.fullmatch(r"(forge|neoforge|fabric)-([a-zA-Z0-9][a-zA-Z0-9.+_-]*)", primary[0]["id"])
    if not match:
        raise ValueError("CurseForge 整合包仅支持 Forge、NeoForge 和 Fabric")
    entries = manifest["files"]
    if not isinstance(entries, list) or len(entries) > 3000:
        raise ValueError("CurseForge 文件列表无效或下载文件过多")
    pins = {}
    for entry in entries:
        if entry.get("required") is False:
            continue
        pid, fid = entry["projectID"], entry["fileID"]
        if any(type(i) is not int or not 0 < i <= 2147483647 for i in (pid, fid)):
            raise ValueError("CurseForge 项目或文件编号无效")
        if pins.setdefault(fid, pid) != pid:
            raise ValueError("CurseForge 文件编号与项目编号冲突")
    prefix = safe_path(manifest.get("overrides", "overrides").rstrip("/")) + "/"
    return base, *match.groups(), pins, prefix


def inspect_pack(path, current):
    with zipfile.ZipFile(path) as z:
        if len(z.infolist()) > 30000 or sum(f.file_size for f in z.infolist()) > 4 * 1024**3:
            raise ValueError("整合包解压后超过 4 GB 或文件过多")
        names = {safe_path(f.filename): f for f in z.infolist() if not f.is_dir()}
        files, copies, pins = {}, {}, {}
        version_id = None
        key = "modrinth.index.json"
        if key in names:
            if names[key].file_size > 16 * 1024**2:
                raise ValueError("清单过大")
            idx = json.loads(z.read(names[key]))
            if idx.get("game") != "minecraft" or idx.get("formatVersion") != 1:
                raise ValueError("不支持该整合包格式")
            deps = idx["dependencies"].copy()
            base = deps.pop("minecraft")
            kind, version = "original", None
            if deps:
                if len(deps) != 1 or not set(deps) <= {"fabric-loader", "forge", "neoforge"}:
                    raise ValueError("只支持原版、Fabric、Forge 和 NeoForge 整合包")
                kind, version = deps.popitem()
                kind = kind.replace("-loader", "")
                if not re.fullmatch(r"[A-Za-z0-9.+_-]+", version):
                    raise ValueError("加载器版本号无效")
            if len(idx["files"]) > 3000:
                raise ValueError("下载文件过多")
            for f in idx["files"]:
                if f.get("env", {}).get("client") in ("unsupported", "optional"):
                    continue
                rel = pack_entry(f["path"])
                if not rel:
                    raise ValueError("不支持的下载位置 " + f["path"])
                files[rel] = file_spec(f, pack=True)
            name = idx["name"]
            version_id = idx.get("versionId")
            prefixes = ["overrides/", "client-overrides/"]
            target = None
        elif "manifest.json" in names:
            manifest = names["manifest.json"]
            if manifest.file_size > 16 * 1024**2:
                raise ValueError("清单过大")
            idx = json.loads(z.read(manifest))
            base, kind, version, pins, prefix = curseforge_manifest(idx)
            name, prefixes, target = idx["name"], [prefix], None
        else:
            if not current:
                raise ValueError("本地 ZIP 需要先在版本库选择对应的游戏和加载器")
            base, kind, version = current["base"], current["kind"], current["loader"]
            name, target = path.stem, current.get("source", current["id"])
            first = {k.split("/")[0] for k in names}
            prefixes = [""]
            if len(first) == 1 and next(iter(first)).lower() not in ROOTS:
                prefixes.append(next(iter(first)) + "/")
        for prefix in prefixes:
            for key, f in names.items():
                if key.startswith(prefix) and (rel := pack_entry(key[len(prefix):])):
                    copies[rel] = f.filename
        if not copies and not files and not pins:
            raise ValueError("整合包没有可导入的客户端文件")
        if not target and any(k.lower().startswith("mods/") for k in (*copies, *files)) and kind == "original":
            raise ValueError("整合包未指定模组加载器")
        if target and kind == "原版" and any(k.lower().startswith("mods/") for k in copies):
            raise ValueError("请先选择对应的模组加载器再导入 ZIP")
        return dict(path=path, name=str(name)[:80], base=base, kind=kind, loader=version,
                    target=target, files=files, pins=pins, copies=copies, version_id=version_id,
                    stamp=path.stat().st_mtime_ns)


PACK_ORIGIN = "https://raw.githubusercontent.com/itchenyyy/SpruceLauncher/main/packs/"


def _pack_bytes(filename, limit):
    with requests.get(PACK_ORIGIN + filename, timeout=(5, 10), stream=True,
                      allow_redirects=False) as response:
        if response.status_code != 200:
            raise ValueError("无法读取 GitHub 整合包目录")
        body = bytearray()
        for chunk in response.iter_content(65536):
            body.extend(chunk)
            if len(body) > limit:
                raise ValueError("在线整合包超出大小限制")
        return body


def sync_featured(cache, bundled):
    index = json.loads(_pack_bytes("shanju.json", 4096))
    version, digest = index["version"], index["sha256"]
    if (not re.fullmatch(r"\d{1,6}(?:\.\d{1,6}){2}", version)
            or not re.fullmatch("[0-9a-f]{64}", digest)):
        raise ValueError("整合包目录格式错误")
    filename = f"shanju-{version}.mrpack"
    for folder in (bundled, cache):
        local = folder / filename
        if local.is_file() and hashlib.sha256(local.read_bytes()).hexdigest() == digest:
            return digest
    raw = _pack_bytes(filename, 32 * 1024**2)
    if hashlib.sha256(raw).hexdigest() != digest:
        raise ValueError("山居下载校验失败，已保留本地版本")
    cache.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=cache) as tmp:
        candidate = Path(tmp) / "preview.tmp"
        candidate.write_bytes(raw)
        plan = inspect_pack(candidate, None)
        if plan["version_id"] != version or not plan["name"].startswith("山居"):
            raise ValueError("整合包与目录不匹配")
    atomic(cache / filename, raw)
    return digest


def featured_packs(roots):
    """Read local release metadata, never loading or executing bundled mods."""
    entries = {}
    skipped = 0
    for root in roots:
        for pattern in ("*.mrpack", "*/*.mrpack"):
            for path in root.glob(pattern):
                try:
                    if not path.resolve().is_relative_to(root.resolve()) or not path.is_file():
                        continue
                    plan = inspect_pack(path, None)
                    version = plan["version_id"]
                    if not isinstance(version, str) or not re.fullmatch(r"\d{1,6}(?:\.\d{1,6}){2}", version):
                        raise ValueError("整合包版本号无效")
                    with path.open("rb") as stream:
                        digest = hashlib.file_digest(stream, "sha256").hexdigest()
                    entries.setdefault(digest, dict(key=digest, path=path, version=version,
                        name=plan["name"], base=plan["base"], kind=plan["kind"],
                        loader=plan["loader"], downloads=len(plan["files"])))
                except (OSError, ValueError, TypeError, KeyError, AttributeError, RuntimeError, zipfile.BadZipFile):
                    skipped += 1
    rows = sorted(entries.values(), key=lambda r: tuple(map(int, r["version"].split("."))), reverse=True)
    return rows, skipped


def import_pack(job, plan, source):
    if plan["pins"] and len(plan["files"]) != len(plan["pins"]):
        raise ValueError("CurseForge 必需文件尚未解析完成")
    if plan["path"].stat().st_mtime_ns != plan["stamp"]:
        raise ValueError("整合包已更改，请重新选择")
    versions = job.root / "versions"
    name = "pack-" + uuid.uuid4().hex[:12]
    with tempfile.TemporaryDirectory(dir=versions, ignore_cleanup_errors=True) as tmp:
        temp = Path(tmp)
        Installer(temp, job.report, job.stop, job.transfers, cache=job.cache).batch("下载整合包文件", plan["files"])
        with zipfile.ZipFile(plan["path"]) as z:
            for n, (rel, member) in enumerate(plan["copies"].items()):
                job.check()
                job.report("导入整合包配置", n, len(plan["copies"]))
                dest = checked(temp, rel)
                dest.parent.mkdir(parents=True, exist_ok=True)
                with z.open(member) as stream, dest.open("wb") as out:
                    while chunk := stream.read(1024**2):
                        job.check()
                        out.write(chunk)
        job.check()
        marker = dict(source=source, title=plan["name"])
        if plan.get("featured"):
            marker["featured"] = plan["featured"]
        save(temp / "spruce-pack.json", marker)
        temp.rename(versions / name)
    return name
