# 云杉启动器 · Spruce Launcher 0.8.0

面向 Windows x64 的非官方 Minecraft Java 版启动器。项目使用 Python、pywebview、Edge WebView2 和 minecraft-launcher-lib。启动器与 Mojang、Microsoft、PCL2 均无隶属关系。

**[下载 Windows 版与查看发行说明](https://github.com/itchenyyy/SpruceLauncher-Releases/releases/latest)**

![云杉启动器首页](preview.png)

v0.8.0 支持在 BMCLAPI 与官方源之间自动切换。游戏、模组和整合包的已校验文件可跨任务复用，支持 Range 的服务器可以从中断位置续传。下载详情会显示当前来源和失败原因。缓存位于启动器数据目录的 `download-cache`，退出启动器后可手动清理。

## 第一次使用

1. 在 Windows 10/11 x64 上双击下载的 `SpruceLauncher-Setup-<版本>-x64.exe`，按中文向导安装。完成后从开始菜单或桌面打开「云杉启动器」。如缺少 Microsoft Edge WebView2，安装向导会尝试联网补装。已有 WebView2 时也可直接运行单文件版 `SpruceLauncher.exe`。
2. 在首页点击狐狸头像设置玩家名。请使用已获授权的游戏，体验游戏可勾选「试玩模式」。
3. 点击「安装游戏」安装最新正式版，或进入「下载」搜索指定版本。在确认框中选择原版、Fabric、Forge 或 NeoForge。下载直接使用各项目的官方服务，需要联网。网络中断后重新安装同一版本即可复用校验通过的文件。
4. 安装结束后点击「启动游戏」。在「版本库」中可以切换版本或修复安装。首页的终端按钮可查看最近一次启动日志。

如已有游戏，在「设置」中更换游戏根目录，选择包含 `versions`、`assets` 和 `libraries` 的可信目录。启动器会读取该目录的启动配置并运行相应代码。默认开启版本隔离，已有存档位于根目录 `saves` 时应关闭隔离并保存设置。切换隔离或更换目录不会复制或删除存档。

安装程序默认将启动器放在 `%LOCALAPPDATA%\Programs\SpruceLauncher`，只为当前用户安装。可通过 Windows「设置 → 应用」卸载。卸载后保留游戏文件和个人设置。

## 启动器更新

从 v0.4.0 起，启动时会检查 GitHub Releases。在「设置 → 启动器更新」可手动检查，或关闭启动时检查。发现新版后，点击「下载并更新」，启动器会分段下载并校验文件的 SHA-256，然后原位升级并自动重启。安装版会静默运行安装程序，单文件版会替换原 EXE。存档、模组和个人设置保留。使用 v0.3.0 的用户需要先手动安装当前版本。

## 0.3.0 模组中心

进入「模组 → 在线浏览」，无需先安装游戏。默认搜索整个 Modrinth 模组库，可按游戏版本、加载器、分类、来源筛选，支持综合、热门、最新、最近更新、下载量排序以及跳页。列表数量来自平台的实时查询，不代表可装到当前实例的数量。

- 搜索支持原名和内置的常用中文别名，例如「钠」「机械动力」「暮色森林」。如需扩充，请在 `%LOCALAPPDATA%\SpruceLauncher\aliases.json` 保存 UTF-8 格式的映射，例如 `{"自定义名称":"Sodium"}`。未匹配词条会直接转交平台搜索。
- 选中 Fabric、Forge 或 NeoForge 实例后，可点「匹配当前实例」。点开项目查看介绍、作者提供的截图和历史版本。安装确认框会分别列出主模组和必需前置模组，并显示版本、已安装或将下载等状态。已有相同文件时会跳过下载。全版本列表只用于浏览。
- 「来源与更新」可添加自己的 [CurseForge API 密钥](https://docs.curseforge.com/rest-api/)，验证后用 Windows DPAPI 加密保存在本机。也可在启动前设置环境变量 `CURSEFORGE_API_KEY`。请勿把密钥发到聊天或写入源码。未配置时仍可使用 Modrinth。CurseForge 接口在开发中用模拟数据测试，未用正式密钥联调。
- 双平台查询每个来源每页最多 20 条，同页中相同项目短名或相同标题与作者的结果合并显示，可在详情页切换来源。各平台单列总数，跨页仍可能重复。CurseForge 的加载器筛选需要游戏版本，最多可翻看前 10,000 个结果，未获分发许可的项目不能直接下载。
- 在「本地模组」手动检查更新，或在「来源与更新」开启进入本地列表时自动检查。仅检查已启用的 JAR。检查会把文件 SHA-1 发给 Modrinth，启动器记录的 CurseForge 模组则使用项目编号。更新需要确认，旧文件备份到实例目录的 `spruce-backups`。如需还原，请退出游戏，将新文件移出模组目录，再把备份放回。整合包可能要求锁定依赖版本，请谨慎更新。

## 游戏安装与个性化

### Forge 和 NeoForge

在「下载」搜索游戏版本并点击「安装」，选择加载器。版本号留空时，Forge 优先选推荐版，NeoForge 优先选稳定版，无稳定版时可能选到测试版。也可填写指定版本号，例如 Minecraft 1.21.1 搭配 Forge 52.1.20 或 NeoForge 21.1.268。两个组合都已通过本机试玩启动测试。处理客户端补丁可能需要几分钟，处理器失败时可检查游戏根目录中的 `spruce-install.log`。Forge 仅支持新版安装包结构，最低支持范围为 Minecraft 1.13，未测试所有版本。

### 下载详情

安装游戏、Java、加载器、模组、整合包或更新启动器时，点击进度条旁的「详情」，可查看并行下载的文件、各自的进度和速度，以及最近完成的文件。点击「收起」或按 Esc 可继续在简略视图查看总速度。速度按最近两秒接收的数据计算，重试产生的流量计入接收量，已缓存文件不计入。服务器未提供大小时只显示已接收的数据量。

### 导入整合包

打开顶部「整合包」即可查看《山居》。启动器先显示内置和已缓存的版本，再从 GitHub 的 [山居目录](packs/shanju.json) 检查更新。新包通过 SHA-256 校验后保存在本机，点「安装」确认后才下载游戏和模组。已安装的实例可以直接切换。升级会新建独立实例，请先备份旧存档。

也可以在启动器程序旁建立「山居」文件夹，放入带三段数字版本号的 Modrinth 整合包，支持一层子目录。点「刷新」读取，启动器不会上传这些文件。维护者发布新包时将 `shanju-版本号.mrpack` 放入 `packs/` 并更新 `packs/shanju.json` 的版本号和 SHA-256。打包时只随附 `packs/` 中的公开文件。

从 Windows 资源管理器将一个 `.mrpack` 或 `.zip` 文件拖到「版本库」内容区，松开后会自动识别。也可以在「下载」或「版本库」点击「导入整合包」。核对游戏版本和加载器后确认，启动器会按需下载并新建独立的 `versions/pack-…` 实例，即使关闭全局版本隔离也不会与原实例共用存档。游戏核心和加载器由基础版本提供，请保留基础版本。请只导入可信来源的文件，启动游戏时模组和脚本可以运行代码。

- Modrinth 格式版本 1 的 `.mrpack` 和含根目录 `modrinth.index.json` 的 `.zip` 均可自动识别。按清单安装游戏及加载器，从 Modrinth CDN 或 ForgeCDN 下载必需客户端文件并校验 SHA-1，跳过可选和仅服务端文件，按顺序应用 overrides 和 client-overrides 中支持的内容。
- CurseForge `.zip` 支持根目录的 `manifest.json`（版本 1）。预览无需密钥。下载时可在导入窗口填写自己的 CurseForge API 密钥。按项目和文件编号获取指定版本的必需模组、资源包及光影包，跳过可选文件。若必需文件不可用、缺少校验值或作者限制第三方下载，启动器会提示文件编号并停止导入。支持清单指定的覆盖目录以及 hotai、minemenu 等配置。
- 无清单的本地 `.zip` 需先选择对应的游戏版本和加载器。支持根目录或单层文件夹中的实际 mods、config、resourcepacks、shaderpacks、saves 等游戏内容。不会导入任意未知目录、启动器配置或 Java。
- 压缩包最多 30,000 个条目，解压后上限 4 GB，清单下载上限 3,000 项。

### 个性化

在「设置 → 个性化」选择预设主题色或任意颜色，调整背景遮罩，点击「保存主题」。更换壁纸立即生效，支持最大 12 MB 的 JPG、PNG、WebP，本地副本存放在启动器配置目录中。点击「恢复默认」可切回内置风景。

## 游戏管理

- 「设置」支持自动或手动选择 Java、调整最大内存和游戏窗口大小。原版安装过程中如找不到所需版本的 Java，将尝试下载对应的 Mojang 运行时。
- 「模组」支持打开当前实例的模组目录，将可信的 .jar 文件放入后刷新列表。禁用时给文件加上 .disabled 后缀，启用时移除后缀。Fabric Loader 不含 Fabric API，需按模组的依赖要求另行安装。
- 默认游戏目录为 `%LOCALAPPDATA%\SpruceLauncher\game`。配置、版本清单和最近一次启动日志分别保存在其上一级目录中的 `settings.json`、`versions.json` 和 `launch.log`。
- 新安装的隔离实例使用 `versions/<版本名>` 保存该版本的存档、设置和模组。多个版本共用根目录中的依赖库和资源。

## 账号与范围

本地昵称无法登录要求正版验证的服务器。微软登录采用系统浏览器和 PKCE，需要在账号页填写已获 Minecraft 服务权限的 Microsoft 公共客户端应用 ID，应用应配置桌面重定向 URI `http://localhost`。无需输入应用密钥。启动器只保存客户端 ID，访问令牌仅用于当前会话。项目未附带应用 ID，尚未通过真实微软账号进行端到端验证。

下载页列出从 1.8 正式版发布日期起的常规正式版和快照。部分旧版本和特殊快照可能不兼容。发行版不包含游戏、模组、Java 或账号。

## 开发与测试

在 Windows x64、Python 3.14 环境中，从项目目录打开 PowerShell 执行以下命令。

```powershell
python -m venv .pack
.pack\Scripts\python.exe -m pip install -r requirements.txt
.pack\Scripts\python.exe -m unittest -v
.pack\Scripts\python.exe launcher.py
.\pack.ps1
.\setup\build.ps1
```

生成安装包需要 Inno Setup 6.5 或更高版本。构建脚本使用 dist 目录中已打包的启动器，并验证微软 WebView2 引导程序的数字签名。

发新版时先更新根目录的 `version.txt`，再运行以上两个打包脚本。在公开的 `itchenyyy/SpruceLauncher-Releases` 创建与版本一致的正式 Release，例如 `v0.4.1`。上传 `dist` 中的新版安装程序、`SpruceLauncher.exe`、`update.json` 和 `SHA256SUMS.txt`，保留原文件名。待附件上传完成后发布为最新版，启动器会读取 `update.json` 中的版本和 SHA-256。

`launcher.py` 处理原生窗口和游戏启动，`installer.py` 处理资源校验、下载和 Java 检测，`loaders.py` 处理 Forge 与 NeoForge，`content.py` 处理在线模组和整合包，`accounts.py` 处理账号，`web/` 包含界面与原创美术资源。依赖许可见 `dist/THIRD_PARTY_NOTICES.txt`。

## 开源许可

云杉启动器的原创代码、文档和项目资源采用 [MIT 许可证](LICENSE)。使用、修改或分发时须保留版权和许可声明。

第三方组件适用其各自的许可证。Python 与随程序打包的依赖见 [第三方许可声明](dist/THIRD_PARTY_NOTICES.txt)。安装程序的简体中文翻译沿用 [上游 MIT 许可证](setup/ChineseSimplified.LICENSE.txt)。安装包所用的 WebView2 引导程序由微软提供，遵循 [微软的 WebView2 分发条款](https://learn.microsoft.com/microsoft-edge/webview2/concepts/distribution)。
