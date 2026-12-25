# 零基础排错手册（Windows）

> 本启动器尚未在 Windows 实机运行，下面是按常见情况整理的排查步骤。**每次只做一小步，做完再试**；仍失败就把 `run.bat` 窗口日志或启动页日志截图发回。

## 0. 先跑自检

双击 `自检.bat`（或在工程目录地址栏输入 `cmd` 回车后执行 `run.bat --check`）。它会逐项检查：

- Python 是否 ≥ 3.10；
- `minecraft-launcher-lib`、`requests` 是否安装；
- tkinter 图形库是否可用；
- 工程目录是否可写；
- 能否探测到 Java；
- 官方版本清单能否访问（8 秒超时）。

哪一项显示“失败”，就按对应小节处理。

## 1. 双击 run.bat 提示“没有找到 Python”

原因：没装 Python，或安装时没勾选 `Add python.exe to PATH`。

处理：

1. 打开 <https://www.python.org/downloads/> 下载最新 Python 3.10+（建议 3.11/3.12）；
2. 安装界面**最下方勾选 `Add python.exe to PATH`**，再点 Install；
3. 安装完成后**关闭所有旧的 cmd/资源管理器窗口**，重新双击 `run.bat`。

如果微软商店弹出“Python”占位页，说明 `python` 命令被商店别名占用：在“设置 → 应用 → 高级应用设置 → 应用执行别名”里关闭 python/python3 别名，或直接用 `py -3` 启动（`run.bat` 已优先尝试 `py`）。

## 2. 提示“Python 版本过低，需要 3.10+”

`run.bat` 会检测版本。请按第 1 节安装新版 Python；安装后确认：新开 cmd 执行 `python --version` 显示 3.10 以上。

## 3. 依赖安装失败（pip 红色报错 / 超时）

`run.bat` 已在默认源失败后自动尝试清华镜像。若仍失败：

1. 确认电脑能正常上网、没有开启拦截 pip 的代理/防火墙；
2. 在工程目录打开 cmd，手动执行：
   ```bat
   .venv\Scripts\python.exe -m pip install -r requirements.txt -i https://pypi.tuna.tsinghua.edu.cn/simple
   ```
3. 若提示权限错误，把工程解压到普通用户可写目录（如 `D:\MCLauncher`），不要放在 `C:\Program Files` 等受保护目录；
4. 不要把工程放在含中文或空格的路径（如 `D:\游戏\MC 启动器\`），建议 `D:\MCLauncher\`。

## 4. 界面打不开 / 一闪而过

- 先看 `run.bat` 窗口最后几行报错；窗口会在异常时 `pause`，不会直接消失。
- 若提示 `ModuleNotFoundError: minecraft_launcher_lib`，说明依赖没装好，回到第 3 节。
- 若提示 tkinter 相关错误：Windows 官方 Python 安装包默认带 tkinter；若你用的是精简版/商店版，建议重装 python.org 官方安装包并勾选 tcl/tk（默认勾选）。
- 本工程在 Linux 云主机只做了 `py_compile` 静态检查，**GUI 未在 Windows 实测**；若出现界面异常，把报错截图发回。

## 5. 版本列表获取失败 / 一直转圈

- “① 启动”页把下载源切到 `bmclapi`，再点“刷新版本列表”；
- 官方清单地址：<https://launchermeta.mojang.com/mc/game/version_manifest_v2.json>，浏览器能打开说明网络可达；
- BMCLAPI 清单：`https://bmclapi2.bangbang93.com/mc/game/version_manifest_v2.json`（国内可用性以你的网络实测为准；其文档站 <https://bmclapidoc.bangbang93.com/>）；
- 注意：本版镜像只作用于**版本列表**；游戏文件下载仍由 mclib 走官方链路，完整库/资产/runtime 加速属后续阶段。

## 6. 安装版本失败（校验失败 / 下载中断 / 磁盘错误）

- `InvalidChecksum`：下载不完整或文件被改动，点“重新安装所选版本（修复）”重试，或换网络/镜像；
- 磁盘空间不足：MC 版本 + 库 + 资产通常需要数 GB，预留空间；
- 路径含中文/空格/权限不足：按第 3 节换目录；
- 安全软件拦截：可临时放行工程目录与 `.venv`（不要关闭杀毒软件整体防护）；
- 安装进度回调来自 mclib，若长时间无变化可取消并重试；本版未做断点续传。

## 7. 找不到 Java / Java 版本不符

- 在“① 启动”页点“重新探测”；仍为空就点“手动选择 java.exe”，定位到 Java 安装目录的 `bin\java.exe`；
- 常见版本对应（**最终以版本 JSON 的 javaVersion 为准**）：

| MC 版本 | 通常需要 Java |
|---|---|
| 1.20.5 / 1.21 及以上 | Java 21 |
| 1.18 – 1.20.4 | Java 17 |
| 1.17 | Java 16 |
| 1.16.5 及以下 | Java 8 |

- 下载建议：Adoptium Temurin（<https://adoptium.net/>）或 Microsoft OpenJDK；安装时记住安装目录；
- 本版“自动下载 Mojang 自带 JVM runtime”仅封装了 mclib `runtime` 接口，**未在 Windows 实测**；若手动安装 Java 更稳妥。

## 8. 点启动后闪退 / 退出码非 0

1. 看启动页“启动日志”最后 30 行；可点“保存日志”存成文件发回；
2. 常见原因：
   - **Java 版本不对**（第 7 节）；
   - **内存太小**：把最大内存调到 2048–4096 MB（大型整合包建议 4096–6144 MB，不要超过物理内存一半）；
   - **版本未安装完整**：回到“② 版本与实例”重新安装/修复；
   - **模组与加载器不匹配**：例如 Fabric 模组装到 Forge 实例；在“③ 模组与资源”核对 MC 版本与加载器；
   - **工作目录/ natives 异常**：删除该实例 `versions\<版本>\natives` 后修复安装（本版删除版本会清整个版本目录，可重装）；
3. 崩溃报告：“② 版本与实例”页点“打开崩溃报告目录”，把最新 `crash-*.txt` 发回。
   - **控制台报 `TypeError: sequence item 0: expected str instance, dict found`，位置在 `launcher\gui.py` 的“启动命令：...”日志拼接行**：旧版本在 `java.executable_path` 为空时调用 Java 自动探测，却把探测返回的候选字典（结构为 `{"path","major","version_text","source"}`）整体当成了 Java 可执行路径；该字典经启动参数组装进入 mclib 命令，使命令首元素变成 dict，日志 `" ".join(...)` 拼接时崩溃，游戏进程其实尚未启动。新版已三层修复：① 启动前从候选字典取 `path` 字符串，配置里若是非字符串也会重新探测；② 日志预览对非字符串元素先 `str()` 转换，不再因拼接崩溃；③ `subprocess` 启动前用 `normalize_command` 把整条命令统一为纯字符串列表。若仍遇到，可手动在 `config.json` 的 `java.executable_path` 填写 `java.exe` 的绝对路径（例如 `C:\\Program Files\\Eclipse Adoptium\\jdk-21.0.5+11\\bin\\java.exe`，以实际安装目录为准）后重启；不要把整个候选字典写进配置。

## 9. 模组安装失败 / 游戏内模组不生效

- Modrinth 搜索需要联网；`install_mod` 会按 MC 版本与加载器匹配，找不到匹配文件会提示“没有找到可用版本”；
- 下载的模组 jar 必须放进**当前实例**的 `mods` 目录（“③ 模组与资源”页可打开目录）；
- 资源包放 `resourcepacks`、光影放 `shaderpacks`、数据包放 `datapacks`；
- 模组版本必须与游戏版本、加载器（Fabric/Forge/Quilt/NeoForge）一致，否则可能崩溃；
- CurseForge 模组本版只解析 manifest，不自动下载（需要 API Key）。

## 10. 整合包导入失败

- `.mrpack`：确认文件完整（扩展名是 `.mrpack`，不是 `.zip` 改后缀）；mclib 会下载模组并解压 overrides，网络失败按第 6 节重试；
- 本地 zip：压缩包内不要多套一层无关目录；本版会自动识别唯一顶层文件夹并上移；
- 本地文件夹：只复制 `mods/resourcepacks/shaderpacks/datapacks/config/saves` 白名单目录；**不会自动安装 MC 版本和加载器**，导入后请到“② 版本与实例”安装对应版本/加载器；
- CurseForge manifest：本版仅展示元数据，不下载 CF 文件。

## 11. 外置登录 / 皮肤站现在能用吗？

**登录请求、令牌保存和启动参数已接入，但真实皮肤站与游戏内生效仍需实机联调；皮肤拉取尚未实现。**

- “账户”页可填写皮肤站 Yggdrasil 地址、用户名、密码和 `authlib-injector.jar` 路径；点击“登录外置账户”会真实请求 `/auth/authenticate`，成功后保存 `accessToken/clientToken/profile_uuid/user_properties` 并切换账户。
- 密码只用于本次登录请求，成功后清空密码框，不写入 `config.json`；但 token 目前仍明文保存在 `config.json`，不要把配置文件发给别人。
- 启动前会校验 token、角色 UUID 和 agent jar；缺少有效 jar 或服务器不支持时会显示中文错误，不会伪装成已注入。
- 联机还需服务端配置 `online-mode=true` 并使用同一 agent；皮肤预览/皮肤 URL 拉取仍为后续能力。详见 `FEATURES.md` 第 4 节与 `ROADMAP.md`。

## 12. 微软正版登录现在能用吗？

登录链路已接入：mclib 8.0 的授权码 + PKCE 流程用于生成授权链接、解析回调 URL/授权码、完成登录和刷新令牌；GUI 可保存你自己的 Azure `client_id/redirect_uri`、令牌和账户快照，并在启动时接入 options。

- 本启动器不内置他人 `client_id` 或凭据；你需要自行注册 Azure 应用，并保证重定向 URI 与应用注册一致。
- 无头 Linux 不能完成真实浏览器授权；Windows 上请按账户页提示复制回调 URL 或授权码完成登录。
- 正版皮肤下载/换肤尚未实现；令牌目前仍明文保存，系统密钥加密待后续。详见 `FEATURES.md` 第 5 节。

## 12.1 版本列表加载慢或一直转圈怎么办？

- 进入“版本”页或点击“刷新版本清单”时，启动器会在后台线程拉取清单，界面显示“正在加载版本清单…”；不要在主线程等待网络。
- 首次成功后清单会缓存到 `cache/version_manifest_cache.json`，默认 600 秒内优先使用缓存；过期后先显示缓存并后台静默刷新。
- 网络失败时会显示中文错误和“重试加载”；可检查网络、代理、BMCLAPI/官方源可达性后重试。
- 首页版本摘要只读取本地已安装版本/当前实例，不会自动发起远程清单请求；远程清单只在版本页或手动刷新时加载。

## 12.2 启动后游戏内不是中文怎么办？

- 确认“设置 → 启动参数与内存 → 启动前自动使用简体中文（游戏内语言）”已勾选并保存。
- 启动前启动器会修改实例游戏目录 `options.txt` 的 `lang=zh_cn`，首次修改会生成 `options.txt.launcher-bak`；该操作不改变启动器界面语言。
- 如果日志提示未检测到完整中文语言文件，说明版本资源可能未下载完整；请先在版本页完成版本/资源下载，再重新启动游戏。
- 若游戏内仍为英文，可在 MC 内“选项 → 语言”手动选择简体中文，并把 `options.txt` 与日志反馈给开发者。

## 12.3 滚动、切页或切换分类后文字消失

本轮已做强制重绘防护：滚动条/滚轮后重绘，切页、资源二级分类、首页账户方式、主题和透明度变化后立即与延时补绘；界面不依赖鼠标悬停或移动来触发文字绘制。

如果 Windows 实机仍出现文字消失：

1. 先关闭启动器，删除 `launcher\__pycache__` 后重新启动，排除旧字节码；
2. 不要把窗口缩到小于 `1080×680`；本版默认固定 `1180×720`，长列表应在页面内部滚动；
3. 切换到“个性化”页，把整窗透明度恢复为 `100%`，再切换主题测试；
4. 若只在高 DPI/缩放显示（如 125%、150%）出现，尝试 Windows 显示缩放改为 100% 后复测，并记录缩放比例；
5. 仍复现时，记录操作路径（滚动/切页/分类/账户切换/主题/透明度）、截图和 `run.bat` 控制台日志；不要只描述“鼠标移上去才显示”，请说明是否每次必现。

说明：Linux Xvfb 无头环境已用控件文本、几何可见性和滚动后截图回归，但无法完全复现 Windows 合成器/DPI 重绘问题，因此 Windows 实机需重点复测。

## 12.4 窗口太小、拥挤或被任务栏遮挡

- 默认窗口为 `1180×720`，固定不可拖拽缩放；版本/资源长列表通过内部滚动查看，不应通过拉高窗口解决。
- 若 Windows 任务栏或显示缩放导致底部按钮不可见，先把显示缩放调到 100%/125% 并确认屏幕高度足够；不要自行把 `config.json` 的 `ui.window_width/window_height` 改到 `1440×900`，旧大尺寸会在启动时迁移回紧凑尺寸。
- 若内容确实拥挤，优先反馈具体页面和截图；下一版可在 `1200×760` 内微调，不回到 `1440×900`。

## 12.5 旧启动器资源导入或模组更新失败

- **旧启动器资源导入**：只读取你主动选择的目录，不会联网或删除源文件；若扫描不到资源，选择包含 `mods/resourcepacks/datapacks/shaderpacks/saves/skins` 等目录的实例目录、`.minecraft` 目录或旧启动器根目录；冲突时可选择跳过、覆盖或重命名。
- **模组更新**：来源不明、缺少 Modrinth 项目 ID 或标准元数据的 jar 会标记“无法识别来源”，不会猜测更新；自动下载替换默认关闭，开启前请确认备份选项。
- 下载失败、网络错误或 SHA-1 校验失败时会保留旧 jar；若更新后游戏崩溃，可在实例 `launcher_backups/mods/<时间戳>/` 中找回备份 jar。
- 模组更新必须匹配当前实例的 MC 版本和加载器；Fabric/Forge/NeoForge/Quilt 混用会导致兼容版本被跳过。

## 13. 反馈问题时请提供

1. Windows 版本（Win10/11，64 位）与 Python 版本（`python --version`）；
2. `自检.bat` 完整输出；
3. 启动页日志或 `crash-reports` 最新崩溃报告；
4. 操作步骤（点了哪个按钮、选了什么版本/加载器）；
5. 报错截图（若有）。

> 安全提醒：当前 `config.json` 中的外置/微软 token 仍为明文保存，不要把 `config.json` 发给别人；不要在任何截图里暴露账号密码、access_token、refresh_token 或皮肤站/微软账号。日志已做脱敏，但配置文件本身尚未加密。
