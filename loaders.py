"""Install modern Forge/NeoForge profiles from their published Maven artifacts."""
import hashlib
import json
import os
import re
import subprocess
import tempfile
import time
import zipfile
from pathlib import Path

from minecraft_launcher_lib._helper import get_jar_mainclass, get_library_path
from installer import checked, atomic, read, save, find_java, Cancelled

FORGE = "https://maven.minecraftforge.net/net/minecraftforge/forge"
NEO = "https://maven.neoforged.net/releases/net/neoforged/neoforge"
PROMOS = "https://files.minecraftforge.net/net/minecraftforge/forge/promotions_slim.json"
VERSIONS = "https://maven.neoforged.net/api/maven/versions/releases/net/neoforged/neoforge"


def neo_prefix(base):
    parts = base.removeprefix("1.").split(".") if base.startswith("1.") else base.split(".")
    if len(parts) < 2:
        parts.append("0")
    if not base.startswith("1."):
        parts += ["0"] * (3 - len(parts))
    return ".".join(parts) + "."


def resolve(job, kind, base, version=None):
    job.report(f"匹配 {kind} 版本")
    if not re.fullmatch(r"\d+\.\d+(?:\.\d+)?", base):
        raise ValueError("请选择支持此加载器的正式版")
    if version and not re.fullmatch(r"[\d.]+(?:-[A-Za-z0-9.]+)?", version):
        raise ValueError("加载器版本号不正确")
    if kind == "Forge":
        if base.startswith("1.") and int(base.split(".")[1]) < 13:
            raise ValueError("此安装方式支持 Minecraft 1.13 及之后的 Forge")
        if not version:
            versions = job.load(PROMOS)["promos"]
            version = versions.get(base + "-recommended") or versions.get(base + "-latest")
    elif kind == "NeoForge":
        prefix = neo_prefix(base)
        if not version:
            options = [x for x in job.load(VERSIONS)["versions"] if x.startswith(prefix)]
            stable = [x for x in options if "-" not in x]
            version = (stable or options or [None])[-1]
        elif not version.startswith(prefix):
            raise ValueError("NeoForge 与游戏版本不匹配")
    if not version:
        raise ValueError(f"未找到适用于 {base} 的 {kind}，请更换游戏版本")
    return version


def run_processor(job, args, cwd):
    with tempfile.TemporaryFile() as log:
        proc = subprocess.Popen(args, cwd=cwd, stdout=log, stderr=subprocess.STDOUT,
                                creationflags=subprocess.CREATE_NO_WINDOW)
        until = time.monotonic() + 600
        while proc.poll() is None:
            if job.stop.wait(.25) or time.monotonic() >= until:
                proc.kill()
                proc.wait()
                if not job.stop.is_set():
                    raise RuntimeError("加载器处理超时，请检查网络后重试")
                raise Cancelled()
        if proc.returncode:
            log.seek(0)
            tail = log.read().decode("utf8", "replace")
            atomic(job.root / "spruce-install.log", tail.encode())
            raise RuntimeError("加载器处理失败，详见游戏根目录的 spruce-install.log\n" + tail[-250:])


def processors(job, installer, profile, java, data, tmp, meta):
    root, base = job.root, profile["minecraft"]

    def library(coord):
        path = Path(get_library_path(coord, root))
        return str(checked(root, path.relative_to(root)))

    def parse(value):
        if value.startswith("[") and value.endswith("]"):
            return library(value[1:-1])
        return value.strip("'")

    values = {k: parse(v["client"]) for k, v in profile.get("data", {}).items()}
    values.update(SIDE="client", ROOT=str(root), INSTALLER=str(installer),
                  LIBRARY_DIR=str(root / "libraries"),
                  MINECRAFT_JAR=str(root / f"versions/{base}/{base}.jar"))
    for k, v in values.items():
        if v.startswith("/data/"):
            file = checked(tmp, v[1:])
            atomic(file, data.read(v[1:]))
            values[k] = str(file)
    steps = [p for p in profile.get("processors", []) if "client" in p.get("sides", ["client"])]
    for n, step in enumerate(steps):
        job.check()
        job.report("处理客户端补丁 · " + step["jar"].split(":")[1], n, len(steps))
        args = [re.sub(r"\{(\w+)\}", lambda m: values[m[1]], parse(a)) for a in step["args"]]
        if "DOWNLOAD_MOJMAPS" in args and "--sanitize" not in args:
            job.download(Path(values["MOJMAPS"]).relative_to(root), meta["downloads"]["client_mappings"])
            continue
        cp = list(dict.fromkeys(library(c) for c in step["classpath"] + [step["jar"]]))
        main = get_jar_mainclass(library(step["jar"]))
        run_processor(job, [java, "-cp", os.pathsep.join(cp), main, *args], tmp)
    if "PATCHED" in values and not Path(values["PATCHED"]).is_file():
        raise ValueError("未生成加载器客户端补丁")


def install_loader(job, base, kind, version):
    job.report("下载 " + kind + " " + version)
    root = job.root
    meta = read(root / f"versions/{base}/{base}.json")
    major = meta.get("javaVersion", {}).get("majorVersion", 8)
    java = next((exe for exe, v in find_java(root).items() if v == major), None)
    if not java:
        raise ValueError(f"需要 Java {major} 才能安装加载器")
    url = (f"{FORGE}/{base}-{version}/forge-{base}-{version}-installer.jar" if kind == "Forge"
           else f"{NEO}/{version}/neoforge-{version}-installer.jar")
    sha = job.fetch(url + ".sha1").decode().split()[0]
    rel = f"libraries/spruce-installers/{kind}-{base}-{version}.jar"
    job.download(rel, {"url": url, "sha1": sha})
    installer = root / rel
    with zipfile.ZipFile(installer) as z, tempfile.TemporaryDirectory() as tmp:
        profile = json.loads(z.read("install_profile.json"))
        version_data = json.loads(z.read("version.json"))
        if profile["minecraft"] != base or version_data["inheritsFrom"] != base:
            raise ValueError("安装包中的游戏版本不一致")
        files = {}
        for lib in profile["libraries"] + version_data["libraries"]:
            spec = lib["downloads"]["artifact"]
            name = "libraries/" + spec["path"]
            embedded = "maven/" + spec["path"]
            if embedded in z.namelist():
                content = z.read(embedded)
                if spec.get("sha1") and hashlib.sha1(content).hexdigest() != spec["sha1"]:
                    raise ValueError("加载器内置依赖校验失败")
                atomic(checked(root, name), content)
            elif spec["url"]:
                files[name] = spec
        job.batch("下载 " + kind + " 依赖库", files)
        processors(job, installer, profile, java, z, Path(tmp), meta)
    job.check()
    name = version_data["id"]
    if not re.fullmatch(r"[\w.+-]+", name):
        raise ValueError("加载器标识无效")
    version_data.update(jar=base, spruceLoader=kind, spruceVersion=version)
    save(checked(root, f"versions/{name}/{name}.json"), version_data)
    return name
