"""Recognize installed mods without uploading jar files."""
from concurrent.futures import ThreadPoolExecutor
import hashlib

from content import API, mod_context
from curseforge import CurseForge, get_key
from installer import read, save, session


def fingerprint(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha1").hexdigest()


def receipts(home):
    try:
        return read(home / "cf-files.json")
    except (ValueError, OSError):
        return {}


def record(home, files):
    new = {v["sha1"]:dict(id=v["cf"], date=v["date"]) for v in files.values() if "cf" in v}
    if new:
        save(home / "cf-files.json", receipts(home) | new)


def post(path, payload):
    r = session().post(API+path, json=payload, timeout=(6,20))
    r.raise_for_status()
    return r.json()


def check(home, folder, info):
    game, loader = mod_context(info)
    known = receipts(home)
    cf = CurseForge(get_key(home))
    jars = [p for p in folder.glob("*.jar") if p.is_file() and not p.is_symlink()]
    matches, warnings = [], []
    with ThreadPoolExecutor(4) as pool:
        by_hash = dict(zip(pool.map(fingerprint, jars), (p.name for p in jars)))
    recognized = 0
    hashes = [h for h in by_hash if h not in known]
    for i in range(0, len(hashes), 80):
        data = dict(hashes=hashes[i:i+80], algorithm="sha1")
        try:
            with ThreadPoolExecutor(2) as pool:
                original = pool.submit(post,"version_files",data)
                latest = post("version_files/update",dict(data,game_versions=[game],loaders=[loader]))
                originals = original.result()
        except Exception:
            warnings.append("Modrinth 更新检查未完成")
            break
        for sha, old in originals.items():
            if sha not in by_hash:
                continue
            recognized += 1
            new = latest.get(sha)
            if not new or new["project_id"]!=old["project_id"] or new["date_published"]<=old["date_published"]:
                continue
            if game not in new["game_versions"] or loader not in new["loaders"]:
                continue
            matches.append(dict(old=by_hash[sha],sha=sha,source="mr",id=new["project_id"],
                                version=new["id"],name=new["name"],channel=new["version_type"]))

    for sha in known.keys() & by_hash.keys():
        if not cf.key:
            warnings.append("未配置 CurseForge 密钥")
            break
        entry = known[sha]
        try:
            files, _ = cf.versions(entry["id"], game, loader)
        except ValueError:
            warnings.append("CurseForge 更新检查未完成")
            break
        recognized += 1
        new = next((f for f in files if f["releaseType"]==1 and f["fileDate"]>entry["date"]
                    and f.get("isAvailable",True) and f.get("downloadUrl")), None)
        if new:
            matches.append(dict(old=by_hash[sha],sha=sha,source="cf",id=str(entry["id"]),
                                version=str(new["id"]),name=new["displayName"],channel="release"))
    return dict(scanned=len(jars),recognized=recognized,items=matches,warnings=warnings)
