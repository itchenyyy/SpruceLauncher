"""Windows desktop entry point for Spruce Launcher."""
import os
import json
import hashlib
import zipfile
import sys
import base64
import content
import loaders
import launcher_update
from transfers import Transfers
import curseforge
import market
import updates
import re
import subprocess
import threading
import webbrowser
from pathlib import Path

import webview
from minecraft_launcher_lib import command, natives

from accounts import login, offline
from installer import (MANIFEST, Cancelled, Installer, atomic, checked, find_java,
                       java_major, read, save)

WEB = Path(__file__).resolve().parent / "web"
HOME = Path(os.environ["LOCALAPPDATA"]) / "SpruceLauncher"
DEFAULTS = dict(root=str(HOME / "game"), name="Player", selected="", memory=4096,
                java="", width=1280, height=720, isolate=True, client="", demo=False,
                color="#74efaf", shade=0, wallpaper="", autoMods=False,
                autoLauncherUpdates=True)


def versions(root):
    result = {}
    for d in (root / "versions").glob("*"):
        file = d / (d.name + ".json")
        if not file.is_file():
            continue
        try:
            meta = read(file)
            parent = meta.get("inheritsFrom")
            if parent:
                if Path(parent).name != parent or parent in (".", ".."):
                    continue
                base = read(checked(root, f"versions/{parent}/{parent}.json"))
            else:
                base = meta
            main = meta.get("mainClass", "").lower()
            kind = "Fabric" if "fabricmc" in main else "Forge" if "forge" in main or "modlauncher" in main else "原版"
            loader = next((x["name"].split(":")[2] for x in meta.get("libraries", [])
                           if x["name"].startswith("net.fabricmc:fabric-loader:")), "")
            if d.name.startswith("neoforge-") or any("net.neoforged:" in x.get("name","") for x in meta.get("libraries", [])):
                kind = "NeoForge"
            result[d.name] = dict(id=d.name, base=parent or d.name, kind=meta.get("spruceLoader", kind),
                                  loader=meta.get("spruceVersion", loader), managed="spruceLoader" in meta,
                                  java=base.get("javaVersion", {}).get("majorVersion", 8))
        except (OSError, ValueError, AttributeError, KeyError, IndexError, TypeError):
            continue
    for marker in (root / "versions").glob("pack-*/spruce-pack.json"):
        try:
            pack = read(marker)
            source = pack["source"]
            if source in result and "source" not in result[source]:
                name = marker.parent.name
                result[name] = dict(result[source], id=name, source=source, title=pack["title"],
                                    featured=pack.get("featured"))
        except (OSError, ValueError, TypeError, KeyError):
            continue
    return result


class Launcher:
    def __init__(self, home=HOME):
        self.home = home
        self.settings = home / "settings.json"
        self.cache = home / "versions.json"
        self.cfg = DEFAULTS.copy()
        if self.settings.exists():
            try:
                self.cfg.update(read(self.settings))
            except (ValueError, TypeError):
                self.settings.replace(self.settings.with_suffix(".invalid.json"))
        self.account = None
        self.task = None
        self.transfers = None
        self.game = None
        self.lock = threading.Lock()
        self.stop = threading.Event()
        self.catalog = {}
        self.local = {}
        self.java = {}
        self.zoomed = False
        self.log = home / "launch.log"
        self.pending_pack = self.pending_mod = None
        self.pack_paths = {}
        self.update_items = {}
        self.launcher_release = None
        self.can_update = bool(getattr(sys, "frozen", False))

    @property
    def _root(self):
        return Path(self.cfg["root"])

    def _dir(self, name):
        if not name or (not self.cfg["isolate"] and "source" not in self.local.get(name, {})):
            return self._root
        return checked(self._root, f"versions/{name}")

    def _scan(self):
        self.local = versions(self._root)
        if self.cfg["selected"] not in self.local:
            self.cfg["selected"] = next(iter(self.local), "")
        self.java = find_java(self._root)
        if path := self.cfg["java"]:
            if Path(path).is_file() and path not in self.java:
                self.java[path] = java_major(Path(path))

    def _state(self):
        return dict(cfg=self.cfg.copy(), local=list(self.local.values()), java=self.java,
                    hasCF=bool(curseforge.get_key(self.home)),
                    appVersion=launcher_update.VERSION, canUpdate=self.can_update,
                    user=self.account["username"] if self.account else None)

    def _report(self, stage, n=0, total=0):
        self.task = dict(stage=stage, n=n, total=total)

    def _catalog(self, refresh=False, job=None):
        if not refresh and not self.cache.exists():
            return []
        if refresh:
            data = (job or Installer(self._root, self._report, threading.Event())).load(MANIFEST)
            save(self.cache, data)
        else:
            data = read(self.cache)
        self.catalog = {e["id"]: e for e in data["versions"]
                        if e["type"] in ("release", "snapshot") and e["releaseTime"][:10] >= "2014-09-02"
                        and re.fullmatch(r"[\w.+-]+", e["id"])}
        return [dict(id=v["id"], type=v["type"], date=v["releaseTime"][:10])
                for v in self.catalog.values()]

    def _install(self, job, base, kind="original", loader=None):
        if not self.catalog:
            self._catalog(True, job)
        if base not in self.catalog:
            raise ValueError("版本不在下载清单中，请刷新后再试")
        if kind not in ("original", "fabric", "forge", "neoforge"):
            raise ValueError("不支持此加载器")
        if kind in ("forge", "neoforge"):
            family = "Forge" if kind == "forge" else "NeoForge"
            loader = loaders.resolve(job, family, base, loader)
        name = job.install(self.catalog[base], self.java, kind == "fabric", loader)
        if kind in ("forge", "neoforge"):
            name = loaders.install_loader(job, base, family, loader)
        return name

    def _content(self, op, data):
        job = Installer(self._root, self._report, self.stop, self.transfers,
                        cache=self.home / "download-cache")
        selected = self.cfg["selected"]
        info = self.local.get(selected)
        if op == "featuredPacks":
            roots = [WEB.parent / "packs", self.home / "featured"]
            local = Path(sys.executable).parent if getattr(sys, "frozen", False) else WEB.parent
            roots.append(local / "山居")
            rows, skipped = content.featured_packs(roots)
            self.pack_paths = {row["key"]: row.pop("path") for row in rows}
            return dict(rows=rows, skipped=skipped)
        if op in ("packPreview", "featuredPreview"):
            self.pending_pack = None
            # Only native drops supply a Path. Never accept a path string from JS.
            if op == "featuredPreview":
                path = self.pack_paths.get(data)
                if not path or not path.is_file():
                    raise ValueError("整合包已移动，请刷新列表")
                with path.open("rb") as stream:
                    if hashlib.file_digest(stream, "sha256").hexdigest() != data:
                        raise ValueError("整合包已更改，请刷新列表")
            elif isinstance(data, Path):
                path = data
            else:
                picked = window.create_file_dialog(webview.FileDialog.OPEN,
                                                   file_types=("Modpack (*.mrpack;*.zip)",))
                if not picked:
                    return None
                path = Path(picked[0])
            if path.suffix.lower() not in (".mrpack", ".zip") or not path.is_file():
                raise ValueError("请选择一个 .mrpack 或 .zip 整合包文件")
            try:
                plan = content.inspect_pack(path, info)
            except zipfile.BadZipFile:
                raise ValueError("整合包损坏或下载不完整，请重新下载") from None
            except (KeyError, TypeError, AttributeError, json.JSONDecodeError):
                raise ValueError("整合包清单格式不正确，请检查文件") from None
            if op == "featuredPreview":
                plan["featured"] = data
            self.pending_pack = (self._root, plan)
            return dict(name=plan["name"], base=plan["base"], kind=plan["kind"],
                        local=bool(plan["target"]),
                        loader=plan["loader"], curseFiles=len(plan["pins"]),
                        count=len(plan["files"])+len(plan["copies"])+len(plan["pins"]))
        if op == "modPreview":
            job.report("正在检查模组依赖")
            self.pending_mod = None
            replacing = None
            if isinstance(data,str):
                data = dict(source="mr",id=data)
            if "update" in data:
                data = self.update_items.get((self._dir(selected), selected, data["update"]))
                if not data:
                    raise ValueError("请重新检查更新")
                replacing = (data["old"],data["sha"])
            if data["source"] == "cf":
                client = curseforge.CurseForge(curseforge.get_key(self.home))
                files = client.plan(job, info, data["id"],data.get("version"))
            else:
                files = content.mod_plan(job, info, data["id"],data.get("version"))
            target = self._dir(selected)
            preview = content.mod_preview(job, target / "mods", files, replacing)
            self.pending_mod = (target, files, selected, replacing)
            return preview
        if op == "addMods":
            if not self.pending_mod or self.pending_mod[0] != self._dir(selected) or self.pending_mod[2] != selected:
                raise ValueError("请重新选择模组")
            content.add_mods(job, self._dir(selected) / "mods", self.pending_mod[1], self.pending_mod[3])
            updates.record(self.home, self.pending_mod[1])
            self.pending_mod = None
            return self._state()
        if op == "importPack":
            if not self.pending_pack or self.pending_pack[0] != self._root:
                raise ValueError("请重新选择整合包")
            plan = self.pending_pack[1]
            if plan["path"].stat().st_mtime_ns != plan["stamp"]:
                raise ValueError("整合包已更改，请重新选择")
            if plan["pins"]:
                client = curseforge.CurseForge(curseforge.get_key(self.home))
                files = client.pack_files(job, plan["pins"])
                plan = dict(plan, files=files)
                job.check()
            source = plan["target"] or self._install(job, plan["base"], plan["kind"], plan["loader"])
            name = content.import_pack(job, plan, source)
            self.pending_pack = None
        else:
            name = self._install(job, **data)
        self.cfg["selected"] = name
        self._scan()
        save(self.settings, self.cfg)
        return self._state()

    def _launch(self):
        name = self.cfg["selected"]
        if name not in self.local:
            raise ValueError("请先选择已安装的版本")
        info = self.local[name]
        java = self.cfg["java"] or next((path for path, major in self.java.items()
                                         if major == info["java"]), None)
        if not java or not Path(java).is_file():
            raise ValueError(f"需要 Java {info['java']}，请在设置中选择，或在版本库中修复")
        game = self._dir(name)
        game.mkdir(exist_ok=True, parents=True)
        opts = dict(self.account or offline(self.cfg["name"]), executablePath=java,
                    launcherName="SpruceLauncher", launcherVersion=launcher_update.VERSION,
                    jvmArguments=[f"-Xmx{self.cfg['memory']}M", "-Dfile.encoding=UTF-8"],
                    gameDirectory=str(game), customResolution=True, enableLoggingConfig=True,
                    demo=self.cfg["demo"] and not self.account, resolutionWidth=str(self.cfg["width"]),
                    resolutionHeight=str(self.cfg["height"]))
        native_dir = checked(self._root, f"versions/{name}/natives")
        native_dir.mkdir(exist_ok=True, parents=True)
        source = info.get("source", name)
        natives.extract_natives(source, self._root, native_dir)
        opts["nativesDirectory"] = str(native_dir)
        args = command.get_minecraft_command(source, self._root, opts)
        if info["kind"] in ("Forge", "NeoForge") and "-cp" in args and info["base"] != source:
            pos = args.index("-cp") + 1
            base_jar = self._root / "versions" / info["base"] / (info["base"] + ".jar")
            args[pos] = os.pathsep.join(p for p in args[pos].split(os.pathsep) if Path(p) != base_jar)
        args = [a.replace("$"+"{clientid}", self.cfg["client"]).replace("$"+"{auth_xuid}", "0")
                for a in args]
        if "-cp" in args:
            for lib in args[args.index("-cp") + 1].split(os.pathsep):
                if lib and not Path(lib).is_file():
                    raise ValueError(f"缺少 {Path(lib).name}，请在版本库中修复或重新安装")
        self.home.mkdir(parents=True, exist_ok=True)
        with self.log.open("wb") as output:
            self.game = subprocess.Popen(args, cwd=game, stdout=output, stderr=subprocess.STDOUT,
                                         creationflags=subprocess.CREATE_NO_WINDOW)

    def _mods(self, toggle=None):
        if not self.cfg["selected"]:
            raise ValueError("请先选择游戏版本")
        path = self._dir(self.cfg["selected"]) / "mods"
        mods = {p.name: p for p in path.glob("*") if p.is_file()
                and p.name.lower().endswith((".jar", ".jar.disabled"))}
        if toggle:
            src = mods[toggle]
            src.rename(src.with_suffix("") if toggle.lower().endswith(".disabled")
                       else src.with_name(toggle + ".disabled"))
            return self._mods()
        return sorted(mods, key=str.casefold)

    def _configure(self, data):
        new = self.cfg.copy()
        for key, low, high in (("memory", 512, 65536), ("width", 640, 7680), ("height", 360, 4320)):
            if key in data:
                value = int(data[key])
                if not low <= value <= high:
                    raise ValueError(f"数值需在 {low} 到 {high} 之间")
                new[key] = value
        if "name" in data:
            if not re.fullmatch(r"[a-zA-Z0-9_]{3,16}", data["name"]):
                raise ValueError("昵称需要 3–16 个英文字母、数字或下划线")
            new["name"] = data["name"]
            new["demo"] = bool(data["demo"])
            self.account = None
        if "selected" in data:
            if data["selected"] not in self.local:
                raise ValueError("找不到所选版本")
            new["selected"] = data["selected"]
        if "java" in data:
            if data["java"] and data["java"] not in self.java:
                raise ValueError("请重新选择 Java")
            new["java"] = data["java"]
            new["isolate"] = bool(data["isolate"])
        if "color" in data:
            if not re.fullmatch(r"#[\da-fA-F]{6}", data["color"]):
                raise ValueError("主题颜色无效")
            new.update(color=data["color"], shade=max(0, min(75, int(data["shade"]))))
            if data.get("reset"):
                new["wallpaper"] = ""
        if "autoMods" in data:
            new["autoMods"] = bool(data["autoMods"])
        if "autoLauncherUpdates" in data:
            new["autoLauncherUpdates"] = bool(data["autoLauncherUpdates"])
        save(self.settings, new)
        self.cfg = new

    def _action(self, op, data):
        if op == "scan":
            self._scan()
        elif op == "save":
            self._configure(data)
        elif op == "applyLauncherUpdate":
            if not self.can_update or not self.launcher_release:
                raise ValueError("请先检查启动器更新")
            if self.game and self.game.poll() is None:
                raise ValueError("请退出 Minecraft 后再更新启动器")
            self.stop.clear()
            self.transfers = Transfers()
            self._report("正在连接 GitHub")
            try:
                launcher_update.prepare(self.launcher_release, Path(sys.executable), self.home,
                                        self._report, self.stop, self.transfers)
                window.destroy()
            finally:
                self.task = None
                self.transfers = None
        elif op == "sourceSettings":
            if data.get("clear"):
                curseforge.save_key(self.home, "")
            elif data.get("key"):
                curseforge.save_key(self.home, data["key"].strip())
            self._configure(dict(autoMods=data["autoMods"]))
        elif op in ("install", "modPreview", "addMods", "packPreview", "importPack", "featuredPacks", "featuredPreview"):
            self.stop.clear()
            if op in ("install", "addMods", "importPack", "modPreview"):
                self.transfers = Transfers()
                self._report("准备下载")
            try:
                return self._content(op, data)
            finally:
                self.task = None
                self.transfers = None
        elif op == "wallpaper":
            if self.cfg["wallpaper"]:
                image = self.home / "background"
                if image.is_file():
                    return "data:image/" + self.cfg["wallpaper"] + ";base64," + base64.b64encode(image.read_bytes()).decode()
            return ""
        elif op == "pickImage":
            result = window.create_file_dialog(webview.FileDialog.OPEN,
                                               file_types=("Images (*.jpg;*.jpeg;*.png;*.webp)",))
            if result:
                path = Path(result[0])
                if path.stat().st_size > 12 * 1024**2:
                    raise ValueError("请选择不超过 12 MB 的图片")
                raw = path.read_bytes()
                mime = ("jpeg" if raw.startswith(b"\xff\xd8\xff") else "png" if raw.startswith(b"\x89PNG")
                        else "webp" if raw[8:12] == b"WEBP" else None)
                if not mime:
                    raise ValueError("请选择 PNG、JPG 或 WebP 图片")
                atomic(self.home / "background", raw)
                self.cfg["wallpaper"] = mime
                save(self.settings, self.cfg)
        elif op == "play":
            self._launch()
        elif op == "login":
            self.stop.clear()
            self._report("等待浏览器授权")
            try:
                self.account = login(data, self.stop)
                self.cfg["client"] = data
                save(self.settings, self.cfg)
            finally:
                self.task = None
        elif op == "mods":
            return self._mods(data)
        elif op == "choose":
            if data == "root":
                result = window.create_file_dialog(webview.FileDialog.FOLDER)
                if result:
                    self.cfg.update(root=result[0], selected="")
                    self._scan()
                    save(self.settings, self.cfg)
            elif data == "java":
                result = window.create_file_dialog(webview.FileDialog.OPEN,
                                                   file_types=("Java (*.exe)",))
                if result:
                    exe = Path(result[0]).with_name("java.exe")
                    if not exe.is_file() or not (major := java_major(exe)):
                        raise ValueError("无法识别这个 Java 运行时")
                    self.java[str(exe)] = major
                    self._configure(dict(java=str(exe), isolate=self.cfg["isolate"]))
        elif op == "open":
            if data == "log":
                if not self.log.exists():
                    raise ValueError("尚无启动日志")
                os.startfile(self.log)
            else:
                game = self._dir(self.cfg["selected"])
                path = {"game": game, "root": self._root, "mods": game / "mods",
                        "saves": game / "saves", "packs": game / "resourcepacks"}[data]
                path.mkdir(exist_ok=True, parents=True)
                os.startfile(path)
        return self._state()

    def call(self, op, data=None):
        try:
            if op == "status":
                code = self.game.poll() if self.game is not None else None
                if code is not None:
                    self.game = None
                task, transfers = self.task, self.transfers
                if task and transfers:
                    task = dict(task, network=transfers.snapshot())
                value = dict(task=task, playing=self.game is not None, exit=code)
            elif op == "cancel":
                self.stop.set()
                value = True
            elif op == "catalog":
                value = self._catalog(data)
            elif op == "syncFeatured":
                value = content.sync_featured(self.home / "featured", WEB.parent / "packs")
            elif op == "checkLauncherUpdate":
                self.launcher_release = launcher_update.check_latest(
                    self.can_update and launcher_update.is_installed(Path(sys.executable)),
                )
                value = self.launcher_release
            elif op == "openLauncherRelease":
                value = webbrowser.open((self.launcher_release or {}).get("release", launcher_update.RELEASES))
            elif op == "search":
                value = market.search(self.home, **data)
            elif op == "detail":
                value = market.detail(self.home, **data)
            elif op == "updates":
                name = self.cfg["selected"]
                folder = self._dir(name)
                value = updates.check(self.home, folder / "mods", self.local.get(name))
                self.update_items = {(folder,name,i["sha"]):i for i in value["items"]}
            elif op in ("close", "min", "zoom"):
                if op == "zoom":
                    (window.restore if self.zoomed else window.maximize)()
                    self.zoomed = not self.zoomed
                elif op == "min":
                    window.minimize()
                else:
                    self.stop.set()
                    window.destroy()
                value = True
            else:
                if not self.lock.acquire(blocking=False):
                    raise ValueError("请等待当前任务完成")
                try:
                    if self.game and self.game.poll() is None and (op in ("install", "choose", "importPack", "addMods") or
                                                                  (op == "mods" and data)):
                        raise ValueError("请先退出游戏")
                    if op == "play" and self.game and self.game.poll() is None:
                        raise ValueError("游戏正在运行")
                    value = self._action(op, data)
                finally:
                    self.lock.release()
            return {"value": value}
        except Cancelled:
            return {"error": "已取消，已下载并通过校验的文件会保留"}
        except Exception as e:
            return {"error": str(e) or type(e).__name__}


def bind_pack_drop(window, app):
    def on_drop(event):
        files = event.get("dataTransfer", {}).get("files", [])
        if not window.evaluate_js("beginPackDrop()"):
            return
        path = files[0].get("pywebviewFullPath") if len(files) == 1 else None
        if path:
            result = app.call("packPreview", Path(path))
        else:
            result = {"error": "无法读取文件路径，请点击「导入整合包」选择文件"}
        window.run_js(f"finishPackDrop({json.dumps(result)})")

    window.dom.get_element("main").on("drop", on_drop)


class Bridge:
    # Only expose the dispatcher to the embedded browser.
    def __init__(self, app):
        self._app = app

    def call(self, op, data=None):
        return self._app.call(op, data)


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == launcher_update.APPLY_FLAG:
        sys.exit(launcher_update.apply_job(Path(sys.argv[2])))
    app = Launcher()
    api = Bridge(app)
    window = webview.create_window("云杉启动器", str(WEB / "index.html"), js_api=api,
                                   width=1120, height=700, min_size=(870, 560), frameless=True,
                                   easy_drag=False, background_color="#10161d")
    window.events.loaded += lambda: bind_pack_drop(window, app)
    webview.start(gui="edgechromium", icon=str(WEB / "spruce.ico"))
