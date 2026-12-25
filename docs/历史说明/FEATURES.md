# 功能对照表（PCL / HMCL / Prism 常见功能 → 本启动器 MVP 状态）

> 核对日期：2026-12-21。状态含义：
> - **已实现**：代码已写、通过 `py_compile` 静态检查；但**未在 Windows 实机运行**，下载/启动/界面仍需你在 Windows 实测。
> - **部分实现**：核心链路可用或仅覆盖一部分，缺口在“实现方式 / 缺口”列写明。
> - **预留**：只留配置结构、扩展点或接口骨架，本版不执行真实功能。
> - **未实现**：本版不做，列入后续阶段或明确不承诺。
> - **未验证**：云端 Linux 无法运行 tkinter GUI / 下载 / 启动，所有“已实现”均不等于“Windows 跑通”。
>
> 重要前提：本工程是**自研 Python + minecraft-launcher-lib 8.0 + tkinter** 的 MVP，不是 PCL/HMCL/Prism 的复刻；不使用它们的源码、商标或图标。

## 1. 总览状态

| 模块 | 状态 | 一句话结论 |
|---|---|---|
| 版本管理（列表/筛选/缓存/安装/隔离/删除修复） | 已实现（未 Windows 实测） | 官方清单 + BMCLAPI 清单可选；进入版本页后台加载并本地缓存 600 秒，首页不主动远程拉清单；安装走 mclib |
| Java 运行时 | 部分实现（未实测） | 自动探测/手动选择/版本提示；runtime 自动下载仅封装 |
| 启动（离线/参数/进程/日志/停止/退出码） | 已实现（未实测） | 离线闭环代码完成，需 Windows 验证 |
| 账户体系（offline/external/microsoft） | 部分实现（未 Windows 实测） | offline 端到端可用；external/microsoft 已接真实登录/令牌/启动链路，但真实服务、Azure 回调和 Windows 启动待验收 |
| 模组与资源 | 部分实现（未实测） | Modrinth 在线搜索下载 + 本地管理；CF 仅解析 |
| 皮肤/披风 | 预留 | V3 外置账户+皮肤优先；V4 正版；离线 PNG 不做 |
| 整合包导入/导出 | 部分实现（未实测） | mrpack/本地 zip/文件夹导入；zip/mrpack 导出；CF 下载与 CF 导出受限 |
| 备份/恢复 | 已实现（未实测） | 白名单 zip，不含游戏本体 |
| 设置与中文界面 | 已实现（未实测） | 七个一级页面；基础主题；启动器中文界面；`launch.auto_chinese_language` 开关控制启动前写入实例 `options.txt` 的 `lang=zh_cn`（游戏内语言，非启动器界面语言） |
| 工程交付与一键脚本 | 已实现 | run.bat 自动 venv/装依赖；自检.bat；README/排错/路线图 |
| 微软正版登录与正版皮肤 | 部分实现（未 Windows 实测） | 已接 mclib 授权码+PKCE、令牌保存/刷新和启动 options；需用户自填 Azure client_id/redirect_uri；正版皮肤下载/换肤未实现 |
| 外置登录真实联调与皮肤拉取 | 部分实现（未真实皮肤站联调） | 已接 Yggdrasil 登录/刷新、令牌保存、agent 校验和启动参数后处理；皮肤拉取、agent 下载缓存与服务端联调未完成 |
| 启动器自更新 / 服务器列表 / 截图管理 / 代理断点续传 | 未实现 | 见第 3 节后续清单 |

## 2. PC 启动器常见功能逐项对照

| # | PCL/HMCL/Prism 常见功能 | 本启动器状态 | 实现方式 / 缺口与外部依赖 |
|---|---|---|---|
| 1 | 多实例管理：新建/复制/重命名/删除/独立目录 | **已实现（未实测）** | `launcher/instances.py` + GUI“② 版本与实例”；默认 `instances/<id>/` 隔离，也可手动选已有 `.minecraft`。复制仅复制 mods/资源包/config/saves 等用户文件，**不含游戏本体**，新实例需重装版本 |
| 2 | 实例图标 / 实例备注 / 实例分组 | **未实现** | 本版实例只有 id/名称/目录；图标、分组、备注留待后续 UI 迭代 |
| 3 | 版本列表：正式版/快照/旧版筛选、缓存与后台加载 | **已实现（未实测）** | `versions.fetch_version_list_safe` 拉官方 `version_manifest_v2.json`，失败回退 BMCLAPI；`filter_versions` 按 release/snapshot/old_beta/old_alpha 筛选；本地缓存按源隔离、TTL 600 秒、原子写入；进入版本页先显示缓存并后台刷新，手动刷新带代次防护和失败重试，首页启动不主动远程拉清单 |
| 4 | 版本安装与进度条 | **已实现（未实测）** | `installer.install_vanilla` 调 mclib `install.install_minecraft_version`，回调 setStatus/setProgress/setMax 回传 GUI |
| 5 | 版本删除 / 修复（重装） | **已实现（未实测）** | 删除 `versions/<id>` 目录（路径穿越校验）；修复=重新安装同一版本 |
| 6 | 版本隔离（每实例独立游戏目录） | **已实现（未实测）** | 实例显式 `game_directory` 优先，否则工程内 `instances/<id>`；库/资源按实例重复占用磁盘，属隔离的正常代价 |
| 7 | Vanilla / Forge / Fabric / Quilt / NeoForge 安装 | **已实现（未实测）** | `installer.install_loader` 调 mclib 8.0 `mod_loader.get_mod_loader(id).install(...)`；已核对 8.0 源码支持 forge/neoforge/fabric/quilt。加载器版本列表函数已封装，GUI 暂只提供安装入口 |
| 8 | Java 自动探测常见路径 | **部分实现（未实测）** | `java_detect.find_java_candidates` 扫描常见安装根目录并解析 `java -version`；Windows 注册表/更多盘符扫描未做全，可手动选择 |
| 9 | 手动选择 `java.exe` | **已实现（未实测）** | GUI 文件选择器写入 `java.executable_path`，启动时优先使用 |
| 10 | 按 MC 版本提示/选择合适 Java | **部分实现（未实测）** | `required_java_major` 读版本 JSON 的 javaVersion 并与候选比较；1.20.5+/1.21 多需 Java 21、1.18–1.20.4 多需 Java 17、1.16.5 及以下多需 Java 8，**最终以版本 JSON 为准** |
| 11 | 自动下载 Mojang 自带 JVM runtime | **预留（未实测）** | `java_detect.ensure_runtime_for_version` 封装 mclib `runtime.install_jvm_runtime`，但 GUI 未接按钮、未在 Windows 验证；runtime 清单来自 `launchermeta.mojang.com` |
| 12 | 内存设置 / 额外 JVM 参数 | **已实现（未实测）** | 启动页内存 Spinbox + JVM 参数输入；`launcher.build_options` 组装 `-Xms/-Xmx` 与 jvmArguments |
| 12.1 | 启动后游戏内自动简体中文 | **部分实现（未 Windows/MC 实测）** | `launcher/game_language.py` 在启动前把实例游戏目录 `options.txt` 的 `lang` 设为 `zh_cn`，保留其他键值并备份；设置页开关持久化到 `launch.auto_chinese_language`；mclib 8.0 无语言 options，因此不硬塞 `--lang`；中文语言文件缺失时明确提示，不阻断启动 |
| 13 | 离线账户（用户名 + 离线 UUID） | **已实现（未实测）** | `config.offline_uuid` 按 `MD5("OfflinePlayer:"+name)` 后置版本/变体位生成，与 Java `nameUUIDFromBytes` 同算法；账户列表可增删切换 |
| 14 | 外置账户（Authlib Injector / 皮肤站，如 LittleSkin） | **部分实现（未真实皮肤站联调）** | 见第 4 节；GUI 可发起真实 Yggdrasil `/auth/authenticate`、刷新令牌、保存 `accessToken/clientToken/profile_uuid/user_properties`，启动前校验 token/角色/agent 并后处理命令；密码不写入配置，token 目前明文保存；皮肤拉取、agent 自动下载缓存和服务端联机配置仍待验证 |
| 15 | 微软正版账户（OAuth + 令牌） | **部分实现（未 Windows 实测）** | mclib 8.0 `microsoft_account` 已封装授权码+PKCE（`get_secure_login_data/parse_auth_code_url/complete_login/complete_refresh`），**无设备码流程**；GUI 要求用户填写自己的 client_id/redirect_uri，提供浏览器授权和回调 URL/授权码粘贴，保存令牌并接入启动 options；令牌加密存储与正版皮肤 API 待后续 |
| 16 | 模组搜索 / 下载 / 安装 / 卸载 / 版本匹配 | **部分实现（未实测）** | Modrinth `/v2/search`、`/v2/project/{id}/version`、主文件下载（`.part` 临时文件 + `os.replace`）；按 MC 版本/加载器匹配，失败降级；卸载=本地文件删除（带目录校验）。**CurseForge 自动下载需 API Key，未实现** |
| 17 | 资源包 / 光影包 / 数据包管理 | **部分实现（未实测）** | 「资源」页已预留数据包、资源包、光影包分类；当前提供本地目录识别、列表查看、打开目录、复制本地文件和刷新。启用/禁用、在线搜索下载、依赖与预览未在本轮实现；模组页保留既有 Modrinth 在线搜索/安装控件 |
| 18 | 地图（saves）管理 | **部分实现（未实测）** | 「资源」页地图/存档分类可识别含 `level.dat` 的存档文件夹、打开存档目录、查看本地列表和刷新；存档可随备份/导出打包。复制/备份/删除/重命名/地图管理界面未实现（`localfiles.list_saves` 已封装） |
| 19 | 整合包导入（mrpack / CF manifest / 本地 zip / 文件夹） | **部分实现（未实测）** | 见第 3 节 A |
| 20 | 整合包导出 / 实例分享（zip / mrpack） | **部分实现（未实测）** | 见第 3 节 A |
| 21 | 皮肤 / 披风（外置优先，正版后续） | **预留（未实现）** | 账户数据结构含 `skin_url/model/cape_url`；V3 外置皮肤站拉取、V4 Mojang API 换肤；离线 PNG 注入按用户决定降级为可选、本版不做；详见第 5 节 |
| 22 | 游戏目录选择 / 下载源切换 / 镜像 | **部分实现（未实测）** | 实例可自定义游戏目录；版本清单可切 official/bmclapi（失败自动回退）。**mclib 安装链路硬编码官方库/资产/runtime 域名，完整 BMCLAPI 加速（域名改写/monkeypatch）未做** |
| 23 | 代理设置 / 下载并发 / 断点续传 / 重试 | **未实现** | 本版未暴露代理；mclib 内部下载有校验与重试但未暴露并发/断点参数；Modrinth 下载为单流。列入后续 |
| 24 | 启动实时日志 / 日志保存 | **部分实现（未实测）** | `launcher.launch_game` 用 Popen 逐行读 stdout 入队列显示；可手动“保存日志”。**自动写 `logs/` 文件、日志轮转未做** |
| 25 | 停止进程 / 退出码提示 / 崩溃状态 | **部分实现（未实测）** | `stop_process` 先 terminate 等待再 kill；退出码非 0 提示查看日志；可打开 `crash-reports` 目录；**崩溃报告自动解析/一键反馈未做** |
| 26 | 游戏窗口 / 进程管理（任务管理器式） | **未实现** | 仅持有当前 Popen 句柄用于停止；多游戏实例并发、窗口标题识别、进程树清理未做 |
| 27 | 备份 / 恢复（存档、配置、mods） | **已实现（未实测）** | `backup_instance` 白名单目录打 zip（含 `instance-backup.json`）；`restore_backup` 只解压白名单顶层并防路径穿越；GUI 在“⑤ 设置”页 |
| 28 | 主题 / 外观（主题、整窗透明度、背景图） | **部分实现（未 Windows 实测）** | 竹青主题与 ttk 主题切换；「个性化」页支持整窗透明度（15–100%）、本地背景图、填充覆盖/适配模式与遮罩浓度；Pillow 缺失时回退原生 PNG/GIF。Windows `-alpha`、DPI 缩放与背景可读性需实机验证；亚克力/玻璃拟态未做 |
| 28.1 | 顶部一级导航 + 页内二级分类 | **已实现（未 Windows 实测）** | 顶部为首页/版本/实例/资源/账户/个性化/设置七个一级分类；版本页内分原版游戏/模组加载器/已装版本，资源页内分模组/整合包/数据包/资源包/光影包/地图存档/皮肤；低频操作收进「更多」菜单或页面卡片/弹窗 |
| 29 | 游戏内截图管理 | **部分实现（未实测）** | 可打开 `screenshots` 目录；未做缩略图浏览/复制/删除界面 |
| 30 | 服务器列表（多人游戏收藏） | **未实现** | 本版不管理 `servers.dat`；可后续作为实例内文件管理项 |
| 31 | 更新检查 / 启动器自更新 | **未实现（预留）** | 未接入版本检查与自更新；后续可做 GitHub/代码仓库 release 检查 + 替换脚本，需谨慎处理 Windows 文件占用 |
| 32 | 中文界面 / 零基础一键脚本 / 环境自检 | **已实现（未实测）** | 顶部七个中文一级分类（首页/版本/实例/资源/账户/个性化/设置），版本与资源页内另有二级分类；`run.bat` 探测 python/py、校验 ≥3.10、自动 venv、装依赖（失败回退清华镜像）；`自检.bat`/`main.py --check` 检查 Python/mclib/requests/tkinter/目录权限/Java/清单网络 |
| 33 | 配置加密存储（令牌） | **未实现（当前有明文风险）** | 离线用户名/UUID 可普通保存；当前外置/微软 `access_token/refresh_token/client_token` 仍明文保存在 `config.json` 与账户快照中，日志已脱敏但配置文件未加密；计划后续接入 Windows keyring/DPAPI（keyring 或 pywin32 win32crypt），跨平台回退方案另行设计 |
| 34 | 启动器自身日志与错误排查文档 | **部分实现** | `TROUBLESHOOTING.md` 覆盖常见问题；GUI 有日志页；自动日志文件未做 |

## 3. A. 整合包导入 / 导出专项（重点核查）

### 3.1 导入

| 来源/格式 | 状态 | 实现方式与边界 |
|---|---|---|
| **Modrinth `.mrpack`**（本质 zip，含 `modrinth.index.json`） | **已实现（未 Windows 实测）** | `installer.install_mrpack` 调 mclib 8.0 `mrpack.get_mrpack_information` / `mrpack.install_mrpack`：解析 name/minecraftVersion/dependencies/optionalFiles，下载 `index.files` 中文件到实例目录，解压 `overrides/` 与 `client-overrides/`，再安装 MC 版本与 forge/neoforge/fabric/quilt 加载器。`modpack_directory` 与 `minecraft_directory` 都传实例目录，实现隔离。GUI 入口：“② 版本与实例 → 导入 .mrpack”。**可选文件（optionalFiles）参数已封装但 GUI 未做勾选界面** |
| **CurseForge manifest 结构**（`manifest.json`：minecraft.version、modLoaders、files[projectID/fileID/required]） | **部分实现（仅解析元数据）** | `localfiles.parse_curseforge_manifest` 解析名称/MC 版本/加载器/文件清单并在弹窗展示；**自动下载 CF 文件需要 CurseForge API Key（官方 API 条款），本版不实现**。建议改用 mrpack、本地文件夹/zip，或 V2 接入带 Key 的 CF API |
| **本地文件夹形式整合包**（含 mods/resourcepacks/config/saves 等） | **已实现（未实测）** | `import_local_folder` 仅复制白名单目录、合并不删目标；GUI 入口“导入本地文件夹” |
| **本地 zip 压缩包**（根目录直接含 mods/config，或唯一顶层文件夹包裹） | **已实现（未实测）** | `import_local_zip` 用 `_safe_extract_zip` 防 `../` 穿越；唯一顶层文件夹且含 markers 时自动上移合并；GUI 入口“导入本地 zip” |
| **导入时解析版本/加载器/模组/资源包/配置并创建独立实例** | **部分实现** | mrpack 由 mclib 完成版本/加载器/模组安装与 overrides 解压；本地 zip/文件夹只复制用户文件，**不会自动安装 MC 版本或加载器**，需用户在“② 版本与实例”手动安装对应版本/加载器 |

### 3.2 导出

| 导出形式 | 状态 | 实现方式与边界 |
|---|---|---|
| **通用 zip**（实例配置 + mods/resourcepacks/shaderpacks/datapacks/config，saves 可选） | **已实现（未实测）** | `localfiles.export_instance_zip` 写 `instance-manifest.json` + 白名单目录；GUI 可选择是否包含存档 |
| **Modrinth `.mrpack`** | **部分实现（未实测）** | `localfiles.export_mrpack` 生成 `modrinth.index.json`（formatVersion 1，dependencies 记录 minecraft 与可选加载器），用户文件放入 `overrides/`。**诚实边界：`files` 为空，不解析 Modrinth 下载 URL/sha1，因此其他启动器导入时不会自动下载模组，只会原样解压 overrides**；若要在 Modrinth 平台发布或让他人自动下载，需按官方规范补全 `files` 条目（下载 URL、hashes.sha1、环境标记） |
| **CurseForge 格式导出**（manifest.json + 模组文件 + overrides） | **未实现** | CF 导出需要额外元数据（projectID/fileID、manifest 结构、可选的 CF API 校验），且他人版权模组分发受许可限制；本版不生成 CF manifest |
| **导出当前实例为可分享包** | **部分实现** | 通用 zip 可直接分享给同样使用本启动器/手动解压的用户；mrpack 为 overrides 方式；**不含官方游戏 jar/libraries/assets/natives/runtime**（版权与体积原因） |

### 3.3 版权 / 分发边界（导入导出都适用）

- **不打包官方游戏文件**：Minecraft 官方 jar、libraries、assets、natives、JVM runtime 受 Mojang/Microsoft 版权与许可约束，导出/备份白名单只含用户文件目录。
- **他人版权模组/资源**：能否随整合包再分发取决于各模组许可证（部分模组禁止二次分发或要求署名）；本启动器不内置任何模组文件，也不替用户判断许可。
- **存档**：`saves` 可能含玩家创作与他人建筑，分享前请确认权限；导出/备份默认在 GUI 询问是否包含存档。
- **皮肤/账号**：外置/微软令牌与账号信息不进入导出包；`config.json` 含离线用户名与（未来的）加密令牌，分享实例时不要附带。

## 4. 外置账户 / 皮肤站（V3 优先项，本版预留）

### 4.1 外置账户是什么

- 玩家在**第三方皮肤站/外置登录服务**（如 LittleSkin 等）注册账号；启动器通过 **Authlib Injector**（Java Agent）或对应认证方式，把游戏的认证指向该皮肤站的 Yggdrasil API。
- **单人游戏**：客户端加 `-javaagent:authlib-injector.jar=<服务地址>` 并使用皮肤站账号登录后，单人世界即可使用该身份与皮肤（具体以皮肤站文档为准）。
- **联机服务器**：**服务端也必须允许外置登录**（`server.properties` 设 `online-mode=true` 并在服务端启动命令加同一 agent；BungeeCord/Velocity 拓扑下代理端 online-mode=true 且加 agent，后端子服 online-mode=false 且同样加 agent）。仅客户端配置而服务端未配置则无效；多人游戏中所有玩家都需用外置登录启动且服务端正确配置。
- **外置账户不替代微软正版**：外置登录走皮肤站/Yggdrasil 体系，正版走 Mojang OAuth；二者可并存，外置账号不能登录正版服务器，也不能绕过正版验证。

### 4.2 皮肤获取与更换（V3 目标）

- 登录后通过皮肤站 API/账号体系获取玩家名、UUID、皮肤 PNG、披风、模型（经典 classic / 纤细 slim），启动时注入；
- 区分两件事：
  - **启动器内皮肤预览**：GUI 拉取皮肤 PNG 并展示（V3 做）；
  - **游戏内实际生效**：依赖 authlib-injector 与服务端/客户端认证配置，启动参数与 agent 正确才生效；
- **“自己可见”与“他人可见”**：
  - 外置登录 + 服务端正确配置时，联机玩家通过服务端/皮肤站体系看到皮肤；
  - **CustomSkinLoader（CSL）类客户端模组是另一套机制**：它是客户端模组，本地皮肤默认放在 `.minecraft/CustomSkinLoader/LocalSkin/skins/<用户名>.png`；**朋友也必须安装 CSL 才能看到你的本地皮肤，且本地皮肤不能让未安装该模组的人看到**。用户已决定离线 PNG 皮肤不做，CSL 仅作为未来可选降级方案，本版不实现。

### 4.3 技术落地与本版边界

- **mclib 8.0 支持边界（已核对源码）**：`minecraft_launcher_lib` 8.0 **没有 external/yggdrasil/authlib 模块，也没有 skin 模块**；`command.get_minecraft_command` 生成的命令中 `${user_type}` 硬编码为 `"msa"`、`${user_properties}` 硬编码为 `"{}"`。因此外置登录需要：
  1. 自行组装/后处理启动参数：`--username`、`--uuid`、`--accessToken`、`--userProperties`、`--userType`（外置体系通常为 `mojang`）；
  2. JVM 参数注入 `-javaagent:authlib-injector.jar=<API 根地址>`（可选 `-Dauthlibinjector.yggdrasil.prefetched=<Base64 元数据>`）；
  3. 登录流程：Authenticate（用户名+密码）→ 有 selectedProfile 直接用，否则从 availableProfiles 选角色 → Refresh；启动前 Validate，失效则 Refresh，再失效则重新登录；
  4. 启动前并行下载/缓存 agent jar、GET API 根预取元数据、组装参数。
- **本轮已接入的登录链路（mock 回归通过，未真实皮肤站联调）**：`launcher/external_auth.py` 提供 `yggdrasil_authenticate/refresh/validate/profile`、`external_jvm_arguments`、`build_external_options`、`apply_external_to_command`；`launcher/launcher.py` 的 `auth.mode=external` 分支会调用它们；GUI 账户页可保存 server_url/username/agent_jar，发起真实 Yggdrasil 登录、刷新令牌、保存账户快照并在启动前校验 agent jar。密码只在登录请求内存中使用且成功后清空，不写入 `config.json`；但 `access_token/client_token` 目前仍明文保存在 `config.json`，尚未接入系统密钥存储。
- **需要用户提供/配合的信息**：
  - 皮肤站 Yggdrasil API 根地址（如 LittleSkin 示例 `https://littleskin.cn/api/yggdrasil`，**以你选择的皮肤站官方文档为准**）；
  - 皮肤站账号与密码（V3 登录时输入，不写入配置文件）；
  - `authlib-injector.jar` 文件（从官方仓库/下载站获取，见下）；
  - 联机时服务端管理员配合配置 `online-mode` 与 agent。
- **来源（2026-12-21 核对，后续以官方为准）**：
  - authlib-injector 仓库 <https://github.com/yushijinhun/authlib-injector>；下载站 <https://authlib-injector.yushi.moe/>；wiki <https://yushijinhun.github.io/authlib-injector>
  - LittleSkin 外置登录手册 <https://manual.littleskin.cn/yggdrasil/>；客户端配置 <https://manual.littlesk.in/yggdrasil/client>；服务端配置 <https://manual.littleskin.cn/yggdrasil/authlib-injector>
  - 启动器接入社区文档（参数模板替换表/流程）<https://authlib.angelic.industries/>
  - **不确定项**：Yggdrasil 标准路径（`/auth/authenticate` 等）来自社区文档与皮肤站手册，未直接抓取 authlib-injector 官方 wiki 规范页；不同皮肤站前缀/字段可能有差异，V3 接入时以所用站点文档与实际响应为准。

## 5. 微软正版登录与正版皮肤（登录链路已接入，皮肤仍未实现）

> 本轮状态：GUI 已使用 mclib 8.0 的授权码 + PKCE 完成登录 URL 生成、回调 URL/授权码解析、`complete_login`、`complete_refresh`、令牌保存、账户切换和启动 options 接入；无头 Linux 不能完成真实浏览器授权，Windows + 用户自有 Azure 应用仍需实机验收。正版皮肤下载/换肤尚未实现。

- **登录流程（Java 版微软 OAuth）**：浏览器/本地回调授权 → Microsoft 账号登录 → Xbox Live 认证（XBL）→ XSTS 授权 → Minecraft 服务登录（`login_with_xbox`）→ 拿到 Minecraft accessToken/refreshToken；mclib 8.0 `microsoft_account.py` 已封装授权码 + PKCE（S256 + state）与刷新，**未封装设备码流程**（设备码需自建或等待库更新；本次未实测设备码端点）。
- **合规风险**：使用 mclib 微软登录需要在 Azure 注册应用（client_id/redirect_uri）；公共客户端（无 client_secret）配合 PKCE 可行，但应用注册、重定向 URI 与服务条款需自行评估；不得使用他人 client_id 或共享账号。
- **正版皮肤**：拿到 accessToken 后调用 `https://api.minecraftservices.com/minecraft/profile`（GET 取 id/name/skins/capes）；换肤 `POST /minecraft/profile/skins`（JSON `{url,variant}` 或 multipart `variant=classic|slim` + PNG）；删除 `DELETE /minecraft/profile/skins/active`；披风 `PUT/DELETE /minecraft/profile/capes/active`。请求头 `Authorization: Bearer <Minecraft access token>`，401 表示令牌缺失/无效。
- **来源**：Minecraft Wiki Mojang API 合并文档 <https://minecraft.wiki/w/Minecraft_Wiki:Projects/wiki.vg_merge/Mojang_API>；mclib 微软登录文档 <https://minecraft-launcher-lib.readthedocs.io/en/latest/tutorial/microsoft_login.html>；wiki.vg 认证方案 <https://wiki.vg/Microsoft_Authentication_Scheme>；Azure 注册快速入门 <https://docs.microsoft.com/en-us/azure/active-directory/develop/quickstart-register-app>。
- **不确定项**：皮肤 PNG 尺寸（第三方资料有 64×32/24KB 旧说法，现代皮肤可为 64×64）以 Mojang 官方与实际上传响应为准；“每 IP 2 分钟 200 次请求”为社区二手陈述，非官方 SLA。

## 6. 外部依赖 / 账号 / 服务一览

| 能力 | 依赖外部服务 | 是否需要账号/密钥 | 本版状态 |
|---|---|---|---|
| 版本清单 | Mojang 官方 manifest / BMCLAPI | 否 | 已实现（清单层） |
| 游戏文件下载安装 | Mojang 官方（mclib 内部） | 否（离线可下载，正版验证在启动/登录层） | 已实现（未实测） |
| Modrinth 模组/资源搜索下载 | api.modrinth.com / cdn.modrinth.com | 否（公开 API，需 User-Agent，有速率限制） | 部分实现（未实测） |
| CurseForge 模组下载 | api.curseforge.com | **需要 API Key** | 未实现（仅解析 manifest） |
| 外置账户/皮肤 | 用户选择的皮肤站 Yggdrasil API + authlib-injector | **需要皮肤站账号；agent jar 需自行获取；联机需服务端配合** | 登录/令牌/启动参数已接入；皮肤拉取与真实联调未完成 |
| 微软正版登录/正版皮肤 | Microsoft/Xbox/Minecraft Services | **需要微软账号 + Azure 应用 client_id/redirect_uri** | 登录/令牌/启动接入已完成代码与 mock；皮肤 API 未实现，Windows 实机待验 |
| Java 运行时 | 本地 Java 或 Mojang runtime 清单 | 否 | 探测/手动已实现；自动下载预留 |
| 启动器自更新 | 代码仓库/发布页（待定） | 否 | 未实现 |

## 7. 必须等用户提供信息或在 Windows 实测才能验证的功能

1. **Windows 实机全流程**：Python 安装、`run.bat` 建 venv 与 pip 安装、tkinter 界面显示、版本清单与游戏文件下载、Java 探测、游戏启动与日志、停止进程。
2. **外置账户 + 皮肤（V3）**：皮肤站地址、皮肤站账号、`authlib-injector.jar`、（联机时）服务端 `online-mode` 与 agent 配置；真实 Yggdrasil 响应字段与皮肤 PNG 拉取。
3. **微软正版（V4）**：Azure 应用 client_id/redirect_uri、微软账号、正版拥有情况、Mojang 皮肤 API 换肤。
4. **整合包联调**：真实 `.mrpack`（含加载器依赖与可选文件）、CurseForge manifest 下载（需 Key）、导出包在其他启动器导入。
5. **国内网络与镜像**：BMCLAPI 清单稳定性、pip 清华镜像、Modrinth CDN 可达性、Mojang 下载速度，均需用户网络实测。
6. **exe 打包**：Linux 不能直接产出可运行 Windows exe；需 Windows 上 PyInstaller 打包或 CI，当前未验证。

## 8. 2026-12-21 ui5/topnav 批次界面状态

本轮只收敛界面信息架构与视觉，不把后续资源管理计划提前标成可用：

- **已完成（Linux 无头验证，未 Windows 实测）**：顶部七个一级分类；版本页/资源页二级分类框架；首页启动摘要与快捷入口收敛；个性化透明度/背景图独立页；实例页导入/导出主入口与弹窗格式选择；导入自动识别分类、拖拽区可选降级；按钮层级、间距、选中态、弹窗居中与滚动区域修复。
- **部分完成**：模组本地管理与既有 Modrinth 在线安装；数据包/资源包/光影包/存档的本地目录查看与复制；整合包通用 zip/文件夹导入、`.mrpack` 导入与 zip/`.mrpack` 导出链路。
- **仅预留入口/分类**：资源页整合包跳转、皮肤跳转；资源页各未实现分类的状态说明；设置页/更多菜单中的低频维护入口。
- **未实现**：模组启用/禁用、光影启用/禁用、存档复制/备份/删除、资源包/光影/数据包在线下载与启用、皮肤预览/换肤、`mmc-pack.json` 自动识别、CurseForge 自动下载与 CF 导出、Windows 实机打包与游戏启动验收。
- **验证边界**：`py_compile`、无头冒烟 `SMOKE_RESULT: OK`（335 个控件）、启动模拟回归 26/26、20 张 Xvfb 截图目检通过；这些结果不等于 Windows 实机验收。

## 9. 2026-12-21 第六批：账户/资源/版本缓存/游戏内中文状态

- **已真实接入（Linux mock/冒烟通过，未 Windows 实机）**：首页左侧三账户入口顺序、头像与账户状态；离线账户添加/选择/切换/删除并用于启动；外置 Yggdrasil 登录/刷新/令牌保存/启动参数后处理；微软授权码 + PKCE 登录/刷新/令牌保存/启动 options；首页右侧 7 个资源分类入口与二级页跳转；版本清单本地缓存、后台加载、代次防护、失败重试；启动前 `options.txt` 写入 `lang=zh_cn` 与开关持久化。
- **部分完成 / 需用户材料**：外置账户需真实皮肤站地址、账号密码、有效 `authlib-injector.jar` 与服务端 `online-mode` 配合；微软账户需用户自有 Azure `client_id`/`redirect_uri` 并完成浏览器授权；游戏内中文需版本语言资源完整并在真实 MC 中验证。
- **仍未实现**：token 的 Windows DPAPI/keyring 加密存储；外置/微软皮肤拉取、预览与换肤；agent jar 自动下载缓存；模组/光影/资源包/数据包启用禁用与在线下载；地图存档复制/备份/删除；Windows 真实游戏启动、浏览器授权、皮肤站联调和 exe 打包。
- **安全边界**：密码不写入 `config.json` 且不进入日志；日志/命令预览/错误提示经过脱敏；但 `access_token/refresh_token` 目前仍明文保存在 `config.json` 与账户快照中，不能宣称已加密。
- **验证边界**：本批复跑 `py_compile`、`smoke_pc_ui.py`、`test_auth_home_batch.py`、`test_launch_fix.py`、`test_version_language_batch.py` 均通过，并生成首页/版本加载中/版本完成/设置中文/账户页 Xvfb 截图；这些只证明 Linux 无头环境可构建、可 mock、可渲染，不代表 Windows 实机与真实 MC 启动通过。

## 10. 2026-12-21 第七批：紧凑 UI、资源导入、模组更新、渲染/性能加固

- **窗口与品牌**：默认固定窗口改为 `1180×720`，旧 `1440×900/1280×820` 等偏大尺寸迁移到紧凑尺寸；启动器名称未最终确定，统一使用 `launcher.config.APP_NAME = "MC 启动器（暂名）"` 占位常量，不把“筠遥”作为最终品牌。
- **首页布局**：左侧顺序为登录方式入口（离线/正版/外置）→ 头像 → 账户名/类型/状态 → 内联登录面板 → 启动/停止 → 版本与加载器摘要 → 版本选择/版本设置；顶部导航保留“账户”完整管理页，但顶部不放账户按钮组。右侧强化资源中心七分类和启动状态卡。
- **视觉**：默认主题改为“墨蓝草绿（默认）”，深墨蓝/炭灰底 + 暖白卡片 + 少量草方块绿强调；关键入口补统一自研图标，草方块图标由 Canvas 几何绘制；不复制 PCL 名称、图标、截图、配色组合或素材。
- **版本页**：顶部最新版本卡片 + 正式版/预览版/远古版/愚人节版等分组卡片；版本条目带草方块图标；左侧保留“原版游戏”和“模组加载器（暂名）”占位入口；顶部“更多”附近不新增版本快捷入口。
- **旧启动器资源导入**：`launcher/resource_import.py` 支持用户主动选择本地根目录/实例目录/`.minecraft`，发现多实例和七类资源，SHA-256 去重，默认复制，支持跳过/覆盖/重命名冲突与导入报告；不联网、不内置他人资源。
- **模组更新**：`launcher/mod_updates.py` 支持常见 Fabric/Forge/NeoForge 元数据与 MANIFEST 扫描、Modrinth 匹配、MC 版本/加载器过滤、版本比较、下载、SHA-1 校验、备份、替换和失败回滚；GUI 提供检查、自动更新模式、备份开关、结果树和后台队列。来源不明或无法匹配 Modrinth 的 jar 不猜测更新；自动替换默认关闭。
- **渲染与流畅度**：滚动背景改为 Canvas 图元，滚动/切页/分类/账户切换/主题/透明度变化后强制重绘；无 `<Enter>/<Motion>` 悬停懒加载；GUI 主线程不直接发起 HTTP，版本清单、Modrinth 搜索和模组更新均后台线程加载；资源页切分类只扫描当前分类，版本页先显示本地缓存。
- **验证**：`compileall`、`smoke_pc_ui.py`、`test_auth_home_batch.py`、`test_resource_modupdates_batch.py`、`test_render_redraw_batch.py`、`test_perf_batch.py` 均通过；生成首页/版本/资源/账户 Xvfb 截图。Linux 无头结果不替代 Windows DPI、合成器、真实网络、账户服务和游戏启动验收。
- **安全边界不变**：日志和命令预览已脱敏，但 `config.json` 中 `access_token/refresh_token/client_token` 仍为明文；Windows DPAPI/keyring 加密尚未接入。
