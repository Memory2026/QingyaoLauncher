# Qingyao（青瑶）· 自研 Python Minecraft 启动器

> **macOS 版**：本工程已适配 macOS（Apple Silicon 实机跑通，含真实启动 MC 1.20.1）。
> 启动方式、改了哪些文件、已验证与已知限制，全部见 [`README_macOS.md`](./README_macOS.md)。
> 双击 `Qingyao.app` 或 `启动.command` 即可；Windows 仍按下面的 `run.bat` 用。

> 面向零基础 Windows 用户的 Java 版 Minecraft 启动器最小完整版本（MVP）。
> 本工程在 Linux 云主机编写，已通过 `py_compile`、无头 UI 冒烟、账户/启动/版本缓存/游戏语言 mock 回归与 Xvfb 截图；**但 Windows GUI、真实下载、游戏启动、整合包导入导出、外置/微软账户联调均未在 Windows 实机运行**。
> 首次在你电脑上跑通时，若报错请把窗口日志或截图发回，先看根目录的《更新说明与快速开始_UI19_20261222.md》。

> **当前交付口径（UI19）**：只读两份文件——
> [`更新说明与快速开始_UI19_20261222.md`](./更新说明与快速开始_UI19_20261222.md)（唯一的更新说明 + 快速开始 + 常见问题）
> 与 [`tests/测试结果_UI19.md`](./tests/测试结果_UI19.md)（本轮测试）。
> UI19 默认界面是 Qt（PySide6），`python main.py --ui tk` 可回退旧 Tk 界面；
> 顶部导航已去掉「资源」「账户」，资源在版本下载页、账户在首页。
> 历史版本说明统一放在 `docs/历史说明/`，不需要看。


## 文档（只保留一份当前说明）

| 文档 | 用途 |
|---|---|
| `更新说明与快速开始_UI19_20261222.md` | **当前唯一说明**：本次更新、如何运行、如何回退、功能对照、常见问题、版本与哈希 |
| `tests/测试结果_UI19.md` | 本轮测试清单与结果（951 PASS / 0 FAIL，含云端 Tk 中断说明） |
| `NOTICE_素材来源_UI18.md` | 素材来源与许可边界（程序与测试会读取该文件名） |
| `docs/历史说明/` | 历史版本说明、FEATURES、ROADMAP、TROUBLESHOOTING、旧测试结果；仅供追溯，不必阅读 |

以后每轮只更新 `更新说明与快速开始_UI19_20261222.md`（发版时改日期即可），不再每次新增说明文件。

---

## 0. 先回答最关心的问题：发到电脑上“下载就能直接测试”吗？

**不能保证“下载解压零安装直接运行”，但目标是“装一次 Python 后，双击 `run.bat` 即可测试”。**

- **源码包方式（本包当前交付形式）**：
  1. Windows 上先安装一次 **Python 3.10 或更高版本**（安装时务必勾选 `Add python.exe to PATH`）；
  2. 解压本压缩包到普通目录即可（例如 `D:\Qingyao\`）；UI18 游戏文件默认写入 `D:\Qingyao\游戏版本`，手动自定义目录时建议避免空格和特殊符号；
  3. 双击 `run.bat`：脚本会自动创建虚拟环境 `.venv`、安装 `requirements.txt` 里的依赖，然后打开中文界面；
     缺 Qt 界面依赖（PySide6）时它会问一句「是否现在安装界面依赖？(Y/N)」，按 `Y` 走 `安装界面依赖.bat`，按 `N` 用旧 Tk 界面；
  4. 之后每次测试都只需双击 `run.bat`（依赖已装好，不会重复安装）。
- **为什么不是零环境**：本包是 Python 源码，不是 Windows `.exe`。Python 运行时需要存在；`run.bat` 只负责自动装 Python 依赖，不能替代 Python 本身。
- **关于 `.exe`**：Linux 云主机不能直接产出可在 Windows 运行的 `.exe`（PyInstaller 交叉编译/Wine 对 tkinter、依赖、路径风险高，当前未验证）。如果后续需要 exe，应在一台 Windows 电脑上执行打包，或用 Windows CI 构建；本版不承诺、也不附带未验证的 exe。

**PySide6 只有「源码运行」才需要装，exe 版开箱即用：**

| 运行方式 | 要不要装 PySide6 | 说明 |
|---|---|---|
| **源码运行**（本包：`run.bat` / `python main.py`） | **要**（下载约 193 MB，装完约 634 MB） | 双击 `安装界面依赖.bat` 装一次；不装就自动用旧 Tk 界面 |
| **exe 打包版**（PyInstaller onedir，由 `build_exe.bat` 在 Windows 上产出） | **不要** | exe 里已打进 PySide6 与 Qt 插件，双击即用 |

- **联网时机**：安装依赖（pip）需要网络；版本清单在进入“版本”页或手动刷新时后台拉取并缓存，首页启动只读本地缓存；下载 Minecraft 游戏文件与模组也需要网络。国内网络可能较慢，可在界面切换 BMCLAPI 版本清单镜像，或按《更新说明与快速开始_UI19_20261222.md》的“常见问题”给 pip 换国内源（`run.bat` 已内置默认源失败后自动重试清华镜像）。

### 首次测试最小路径（照做即可）

1. **装 Python**：打开 <https://www.python.org/downloads/> 下载 Python 3.10+，安装界面勾选最下方 `Add python.exe to PATH`，点 Install。
2. **解压**：把 `mc-offline-launcher.zip` 解压到 `D:\Qingyao\` 或其他普通目录，解压后应看到 `run.bat`、`main.py`、`launcher\` 文件夹。
3. **双击 `run.bat`**：首次会自动建 `.venv` 并安装依赖。若弹「是否现在安装界面依赖？(Y/N)」：想要 Qt 新界面按 `Y`（下载约 193 MB），想先跑起来按 `N`。
4. **选版本安装**：在“① 启动”页点“刷新版本列表”，选一个正式版（如 1.21.1），点“安装所选版本”，等待进度条完成。
5. **填离线用户名**：在“账户”区输入英文名（如 `xzz`），点“生成/刷新离线 UUID”。
6. **选 Java 并启动**：Java 区点“重新探测”；若提示缺 Java，按《更新说明与快速开始_UI19_20261222.md》的“常见问题”安装对应版本（1.20.5+/1.21 通常需 Java 21，1.18–1.20.4 需 Java 17，1.16.5 及以下需 Java 8，最终以版本 JSON 为准）。点“▶ 启动游戏”。
7. **可选自检**：双击 `自检.bat`（等价于 `run.bat --check`），查看 Python、依赖、tkinter、目录权限、Java、版本清单网络逐项通过/失败。

> 说明：离线模式不需要微软正版账号，也不需要皮肤站账号；但离线账号**不能登录正版服务器**，皮肤也不会被他人看到（详见 `docs/历史说明/FEATURES.md` 账户与皮肤部分）。

---

## 1. 本版覆盖了什么（功能状态速览）

完整逐项对照见 **[`docs/历史说明/FEATURES.md`](./docs/历史说明/FEATURES.md)**（PCL/HMCL/Prism 常见功能 → 本启动器状态 → 实现方式/缺口）。摘要：

| 模块 | 状态 | 说明 |
|---|---|---|
| 版本列表（官方 manifest + BMCLAPI 可选，正式版/快照/旧版筛选） | 已实现（未在 Windows 实测） | 仅版本列表层支持镜像；游戏文件下载仍走 mclib 官方链路 |
| 原版版本安装与进度、删除/修复 | 已实现（未在 Windows 实测） | 基于 minecraft-launcher-lib 8.0 |
| 版本隔离与专属游戏目录 | 已实现（未在 Windows 实测） | UI18 默认 `D:\Qingyao\游戏版本`，含 versions/libraries/assets/mods 等子目录；非激活实例仍可使用工程内 `instances/<实例id>/`，手动选择其他启动器目录会风险提示 |
| 多实例新建/复制/重命名/删除/切换/打开目录 | 已实现（复制仅复制用户文件） | 复制不含游戏本体，需在新实例重装版本 |
| Java 自动探测/手动选择/版本匹配提示 | 部分实现（未在 Windows 实测） | 自动下载 JVM runtime 仅封装、未实测 |
| 离线账户（用户名 + 离线 UUID） | 已实现 | UUID 按 Java `nameUUIDFromBytes` 同算法生成 |
| 启动参数组装、内存/JVM 参数、工作目录、natives、实时日志、停止进程、退出码提示 | 已实现（未在 Windows 实测） | 进程管理基于 subprocess |
| 模组搜索/下载/安装（Modrinth 公开 API） | 部分实现（未在 Windows 实测） | 仅 Modrinth；CurseForge 下载需 API Key，本版只解析 manifest |
| 资源包/光影/数据包本地管理与复制 | 已实现（未在 Windows 实测） | 在线下载入口仅 Modrinth 项目类型覆盖 |
| 整合包导入：`.mrpack` / 本地 zip / 本地文件夹 / CurseForge manifest 解析 | 部分实现（未在 Windows 实测） | mrpack 安装走 mclib；CF 仅元数据；本地 zip/文件夹已实现 |
| 整合包导出：通用 zip / `.mrpack`（overrides 方式） | 部分实现（未在 Windows 实测） | mrpack 的 `index.files` 为空，不含在线下载 URL/sha1；CF 格式导出不支持 |
| 备份/恢复（mods/配置/存档等白名单） | 已实现（未在 Windows 实测） | 不含游戏本体 |
| 账户体系 offline / external / microsoft | 部分实现（未 Windows 实测） | 离线账户端到端可用；外置 Yggdrasil 与微软授权码+PKCE 已接登录/令牌/启动链路；真实服务、Azure 回调和 Windows 启动待验收 |
| 皮肤数据结构与启动参数扩展点 | 部分实现（预留） | 外置/微软账户快照和启动参数已接入；皮肤拉取、预览与换肤仍未实现 |
| 中文 tkinter 界面（七个一级页面）、设置、日志页、自检 | 已实现（未在 Windows 实测） | 固定 1180×720 紧凑窗口；墨蓝草绿默认主题；启动器中文界面；可开关游戏内 `options.txt` 自动简体中文 |
| 工程交付：requirements、run.bat、自检.bat、README、配置示例、排错文档 | 已实现 | 见目录结构 |

**明确未做/未验证**：微软正版皮肤下载/换肤、外置皮肤拉取与真实皮肤站联调、token 系统密钥加密、CurseForge 自动下载、完整 BMCLAPI 下载加速（库/资产/runtime 域名改写）、代理/并发断点续传、启动器自更新、服务器列表、游戏内截图管理、Windows exe 打包。微软/外置登录代码链路已接入，但需用户提供 Azure 应用、皮肤站账号和 agent jar，并在 Windows 实机验收。详见 `docs/历史说明/FEATURES.md` 与 `docs/历史说明/ROADMAP.md`。

---

## 2. 目录结构

```
mc-offline-launcher/
├── run.bat                  # Windows 一键：探测 Python → 建 venv → 装依赖 → 启动（含 --check）
├── 自检.bat                  # 等价 run.bat --check
├── main.py                  # 入口：python main.py / python main.py --check
├── requirements.txt         # minecraft-launcher-lib、requests
├── config.example.json      # 配置示例（复制为 config.json 后可改；不复制也能运行）
├── README.md                # 本文件（文档索引见下方“文档”一节）
├── 更新说明与快速开始_UI19_20261222.md   # ★ 唯一的更新说明 + 快速开始 + 常见问题
├── NOTICE_素材来源_UI18.md   # 素材来源与许可边界（代码/测试会读取，勿改名）
├── requirements.txt         # 核心依赖（minecraft-launcher-lib、requests）
├── requirements-optional.txt # 可选增强（Pillow、tkinterdnd2）
├── requirements-ui.txt      # Qt 界面依赖（PySide6==6.12.1，Windows+Py3.14 实测通过）
├── 安装可选依赖.bat          # 一键装可选依赖
├── build_exe.bat            # Windows 打包（PyInstaller onedir）
├── docs/
│   └── 历史说明/            # UI15–UI19 历史说明、FEATURES、ROADMAP、TROUBLESHOOTING、旧测试结果
├── .gitignore
└── launcher/
    └── ui_qt/               # UI19 Qt 界面（PySide6；app/window/home_page/versions_page/download_center/theme/images/workers）
    ├── __init__.py
    ├── config.py            # 配置读写、离线 UUID、实例/账户辅助
    ├── check.py             # 环境自检
    ├── java_detect.py       # Java 探测/手动选择/版本匹配/runtime 封装
    ├── versions.py          # 版本清单（官方/BMCLAPI）、本地缓存、已装版本、删除
    ├── instances.py         # 实例增删切换
    ├── installer.py         # 原版/加载器/mrpack 安装封装（mclib 懒加载）
    ├── modrinth.py          # Modrinth 搜索/版本匹配/下载
    ├── mod_updates.py       # 已装模组元数据扫描、兼容更新检查、备份/替换/回滚
    ├── resource_import.py   # 旧启动器/实例目录资源扫描、去重、冲突复制与报告
    ├── localfiles.py        # 本地文件、备份恢复、整合包导入导出、CF manifest 解析
    ├── external_auth.py     # 外置 Yggdrasil 登录/刷新、authlib-injector 参数/命令后处理
    ├── game_language.py     # 启动前写入实例 options.txt 的游戏内 lang=zh_cn
    ├── launcher.py          # 启动 options/命令组装、进程与日志
    └── gui.py               # 中文 tkinter 界面（七个一级页面）
```

运行后会自动生成：

- `.venv/`：本工程独立虚拟环境（`run.bat` 自动创建，可删除后重建）；
- `config.json`：你的设置、离线账户和已登录的外置/微软令牌快照（**不要把含令牌的配置发给别人**；当前令牌为明文存储，尚未加密）；
- `instances/<实例id>/`：默认实例的独立游戏目录（版本隔离），内含 `versions/ mods/ resourcepacks/ config/ saves/` 等。

---

## 3. 常用操作

- **切换/新建实例**：“① 启动”页或“② 版本与实例”页；每个实例独立目录，互不影响。
- **安装加载器**：“② 版本与实例”页选择 Forge/NeoForge/Fabric/Quilt 与 MC 版本后安装（mclib 8.0 `mod_loader` 统一 API）。
- **导入整合包**：
  - `.mrpack`：点“导入 .mrpack”，由 mclib 解析并下载模组、解压 overrides、安装 MC 与加载器；
  - 本地 zip / 文件夹：点对应按钮，安全解压/复制白名单目录；
  - CurseForge：点“解析 CurseForge manifest（仅元数据）”，本版不自动下载 CF 文件（需 API Key）。
- **导出整合包**：“导出通用 zip”（实例清单 + mods/资源包/config/saves 等）或“导出 .mrpack”（overrides 方式；`index.files` 为空，跨启动器自动下载需补全文件条目）。
- **备份/恢复**：“⑤ 设置”页，备份为 zip，恢复时只解压白名单顶层目录并做路径穿越校验。
- **环境自检**：双击 `自检.bat` 或“⑤ 设置”页按钮。

---

## 4. 合规与安全边界（务必阅读）

1. **不打包官方游戏资源**：本工程不含 Minecraft 官方 jar、libraries、assets、natives、runtime；这些在首次安装时由 Mojang 官方或镜像运行时下载，版权归 Mojang/Microsoft。
2. **离线模式仅限个人学习**：离线账户不能登录正版服务器，不能替代微软正版；当前已接入微软授权码 + PKCE 代码链路（需用户自有 Azure 应用并在 Windows 实机验收），外置账号走皮肤站/Yggdrasil 体系，二者并存、互不替代。
3. **不绕过正版验证、不共享他人账号**：不内置任何他人皮肤站账号或微软账号；外置登录需要你自己在皮肤站注册并遵守其条款。
4. **整合包分发版权**：导出的 zip/mrpack 只包含用户文件；他人版权模组、资源、材质能否再分发取决于其许可证，请勿公开发布未授权内容。
5. **令牌存储**：当前外置/微软登录会保存 `access_token/refresh_token/client_token`，但仍明文写入 `config.json` 与账户快照；日志和命令预览已脱敏，配置文件本身尚未加密。后续计划使用 Windows 凭据管理器/DPAPI（keyring 或 pywin32）加密存储；不要把 `config.json` 发给他人。

---

## 5. 主要技术依据（2026-12-21 核对）

- minecraft-launcher-lib 8.0 源码与文档：<https://minecraft-launcher-lib.readthedocs.io/en/latest/>；PyPI：<https://pypi.org/pypi/minecraft-launcher-lib/json>；源码仓库：<https://codeberg.org/JakobDev/minecraft-launcher-lib>
- 官方版本清单：<https://launchermeta.mojang.com/mc/game/version_manifest_v2.json>
- BMCLAPI 镜像文档：<https://bmclapidoc.bangbang93.com/>（清单端点 `https://bmclapi2.bangbang93.com/mc/game/version_manifest_v2.json`，国内可用性以你的网络实测为准）
- Modrinth API 文档：<https://docs.modrinth.com/>
- 外置登录：authlib-injector 仓库 <https://github.com/yushijinhun/authlib-injector>、下载站 <https://authlib-injector.yushi.moe/>、LittleSkin 手册 <https://manual.littleskin.cn/yggdrasil/>、启动器接入社区文档 <https://authlib.angelic.industries/>
- 正版皮肤：Minecraft Wiki Mojang API 合并文档 <https://minecraft.wiki/w/Minecraft_Wiki:Projects/wiki.vg_merge/Mojang_API>
- 微软认证：mclib 文档 <https://minecraft-launcher-lib.readthedocs.io/en/latest/tutorial/microsoft_login.html>；wiki.vg 方案 <https://wiki.vg/Microsoft_Authentication_Scheme>；Azure 应用注册 <https://docs.microsoft.com/en-us/azure/active-directory/develop/quickstart-register-app>

> 以上端点/文档在核对日可访问，后续可能变更；所有“以官方文档为准”的项在 `docs/历史说明/FEATURES.md`、`docs/历史说明/ROADMAP.md` 中均有标注。

---

## 6. 已知限制（诚实清单）

- **未在 Windows 实测**：GUI 显示、pip 安装、游戏下载/安装/启动、Java 探测、整合包导入导出、模组下载、微软/外置账户真实联调均只做了云端静态检查、mock 回归或 Xvfb 截图；
- **已接入但待实机/材料验证**：离线账户启动、外置 Yggdrasil 登录与启动参数、微软授权码 + PKCE 登录与启动 options、版本清单缓存/后台加载、游戏内 `options.txt` 自动中文；
- **未实现**：微软/外置皮肤拉取与换肤、token 系统密钥加密、CurseForge 自动下载、完整镜像加速、代理/断点续传、自更新、服务器列表、exe 打包；
- **本轮已增强但仍需实机验收**：1180×720 紧凑窗口与 Windows DPI 缩放、滚动/切页/主题/透明度后的文字重绘、旧启动器资源导入、模组更新检查/备份/替换框架、版本页卡片化和后台缓存加载；Linux Xvfb 无头回归通过不等于 Windows 合成器和真实网络表现；
- **mclib 8.0 无设备码登录、无 external/yggdrasil 模块、无皮肤模块、无整合包导出函数、无语言启动参数**；外置登录需自行组装启动参数并后处理命令（见 `launcher/external_auth.py`），游戏内语言采用静态写入 `options.txt`（见 `launcher/game_language.py`）。
