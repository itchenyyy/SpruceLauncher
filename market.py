"""Search and project details shared by the two catalogs."""
from concurrent.futures import ThreadPoolExecutor
from itertools import zip_longest
import json
import re
import requests

import aliases
from content import API
from curseforge import CurseForge, CATEGORIES, LOADERS, SORT, available, get_key
from installer import session

PAGE = 20
SOURCES = {"mr":"Modrinth", "cf":"CurseForge"}


def mr_get(path, **params):
    for attempt in range(2):
        try:
            response = session().get(API + path, params=params, timeout=(9,18))
            if response.status_code == 429:
                raise ValueError("Modrinth 请求过于频繁，请稍后再试")
            if response.status_code >= 500 and not attempt:
                continue
            response.raise_for_status()
            return response.json()
        except (requests.Timeout, requests.ConnectionError):
            if attempt:
                raise ValueError("Modrinth 连接超时，请重试") from None
        except requests.RequestException:
            raise ValueError("Modrinth 请求失败，请检查筛选条件或稍后再试") from None


def mr_search(query, offset, size, game, loader, category, sort):
    facets = [["project_type:mod"]]
    if game:
        facets.append(["versions:"+game])
    for tag in (loader, category):
        if tag:
            facets.append(["categories:"+tag])
    data = mr_get("search", query=query, offset=offset, limit=size, facets=json.dumps(facets),
                  index=sort if sort != "relevance" or query else "downloads")
    return data["hits"], data["total_hits"]


def merge(results, names, sort):
    labels = {aliases.norm(v): k for k,v in reversed(list(names.items()))}
    seen, merged = {}, []
    for group in zip_longest(*(items for items, _ in results.values())):
        for source, h in zip(results, group):
            if not h:
                continue
            title = h["title"]
            project = dict(source=source, id=h["project_id"], permitted=h.get("permitted",True))
            slug = h["slug"].casefold()
            identity = (aliases.norm(title), aliases.norm(h.get("author") or ""))
            matches = [("slug", slug)]
            if all(identity):
                matches.append(("credit", identity))
            row = next((seen[k] for k in matches if k in seen), None)
            if row and all(p["source"] != source for p in row["projects"]):
                row["projects"].append(project)
                continue
            row = {k:h.get(k) for k in ("title","description","icon_url","author","downloads",
                                         "date_modified","date_created")}
            row.update(projects=[project], chinese=labels.get(aliases.norm(title)) or labels.get(aliases.norm(slug)))
            for key in matches:
                seen[key] = row
            merged.append(row)
    column = {"downloads":"downloads","newest":"date_created","updated":"date_modified"}.get(sort)
    if column and len(results) > 1:
        merged.sort(key=lambda h:h[column] or (0 if column=="downloads" else ""), reverse=True)
    return merged


def search(home, query="", source="all", game="", loader="", category="", sort="relevance", offset=0):
    if (source not in ("mr","cf","all") or loader and loader not in LOADERS
            or category and category not in CATEGORIES or sort not in (*SORT,"relevance")):
        raise ValueError("不支持该筛选条件")
    offset = max(0, int(offset))
    names = aliases.dictionary(home)
    query = query.strip()[:100]
    translated = aliases.translate(query, names)
    cf = CurseForge(get_key(home))
    calls = {}
    if source != "cf":
        calls["mr"] = mr_search
    if source == "cf" or (source == "all" and cf.key):
        calls["cf"] = cf.search
    results, warnings = {}, []
    with ThreadPoolExecutor(max_workers=2) as pool:
        jobs = {k:pool.submit(fn, translated, offset, PAGE, game, loader, category, sort)
                for k,fn in calls.items()}
        for k, task in jobs.items():
            try:
                rows, total = task.result()
                if total is None:
                    warnings.append("CurseForge 达到翻页上限，请缩小范围")
                else:
                    results[k] = (rows,total)
            except Exception as exc:
                warnings.append(str(exc) if isinstance(exc,ValueError)
                                else SOURCES[k]+" 连接失败，请重试")
    if not results:
        raise ValueError(" · ".join(warnings))
    totals = {k:n for k,(_,n) in results.items()}
    more = any(offset+PAGE < (min(n,10000) if k=="cf" else n) for k,n in totals.items())
    return dict(totals=totals, hits=merge(results, names, sort), more=more, warnings=warnings,
                translated=translated if query!=translated else "", size=PAGE)


def detail(home, source, id, game="", loader="", page=0):
    if not re.fullmatch("[a-zA-Z0-9_-]+",id) or source not in SOURCES:
        raise ValueError("项目编号无效")
    page = max(0,int(page))
    if source == "cf":
        cf = CurseForge(get_key(home))
        with ThreadPoolExecutor(2) as pool:
            future = pool.submit(cf.project,id)
            files, total = cf.versions(id,game,loader,page)
            mod = future.result()
        versions = [dict(id=str(f["id"]), name=f["displayName"], date=f["fileDate"][:10],
                         channel={1:"release",2:"beta",3:"alpha"}.get(f["releaseType"],""),
                         tags=", ".join(f.get("gameVersions",[])[:7]),
                         enabled=available(mod) and f.get("isAvailable", True) and bool(f.get("downloadUrl")))
                    for f in files]
        return dict(title=mod["name"], summary=mod["summary"], permitted=available(mod),
                    gallery=[s["url"] for s in mod.get("screenshots",[])[:12]],
                    tags=[c["name"] for c in mod.get("categories",[])],
                    versions=versions, total=total)
    filters = {}
    if game:
        filters["game_versions"] = json.dumps([game])
    if loader:
        filters["loaders"] = json.dumps([loader])
    with ThreadPoolExecutor(2) as pool:
        future = pool.submit(mr_get, "project/"+id)
        files = mr_get(f"project/{id}/version", **filters)
        mod = future.result()
    allowed = mod["project_type"]=="mod" and mod["client_side"]!="unsupported"
    versions = [dict(id=f["id"], name=f["name"], date=f["date_published"][:10],
                     channel=f["version_type"], tags=", ".join(f["loaders"]+f["game_versions"][-5:]),
                     enabled=allowed and f.get("environment")!="server_only")
                for f in files[page*50:page*50+50]]
    return dict(title=mod["title"], summary=mod["description"], permitted=allowed,
                gallery=[g["url"] for g in mod["gallery"][:12]],
                tags=mod["loaders"]+mod["categories"], versions=versions, total=len(files))
