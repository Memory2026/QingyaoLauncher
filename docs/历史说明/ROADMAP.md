# 后续功能路线（V2–V4）与时间粗估

> 本文件说明当前 MVP 之后的分阶段方案、预留接口、外部依赖与**粗略时间预期**。
> 时间不是开发承诺：零基础用户在 Windows 上配合测试、每轮反馈，实际耗时取决于网络、排错、皮肤站/微软账号与服务端配合。核对日期：2026-12-21。

## 1. 当前位置：MVP 源码包（离线闭环 + V2 基础 + V3/V4 预留）

本次交付不是“只做离线启动”的最小 V1，而是按用户要求扩展后的 **MVP 最小完整版本**：

- 已覆盖：版本列表/缓存/安装/隔离、Java 探测与手动选择、离线账户与启动、Modrinth 模组与本地资源管理、旧启动器资源导入、模组更新检查/备份/替换框架、整合包导入导出（部分）、备份恢复、中文界面、自检与一键脚本；首页固定 1180×720 紧凑布局、左侧“登录方式→头像→账户状态→内联面板→启动区”、右侧 7 个资源快捷入口；
- 已接入代码链路：外置 Yggdrasil 登录/刷新/令牌保存/启动参数后处理、微软授权码 + PKCE 登录/刷新/令牌保存/启动 options、启动前实例 `options.txt` 游戏内简体中文配置；
- 仍需实机或外部材料：外置真实皮肤站/agent/服务端联调、微软 Azure 浏览器授权与正版皮肤、token 系统密钥加密、CurseForge 自动下载、完整镜像加速、代理/断点续传、自更新、exe 打包。

代码在 Linux 云主机完成 `py_compile`、无头 UI 冒烟、mock 登录/启动/版本缓存/语言配置回归与 Xvfb 截图；**GUI 真实点击、下载、启动、整合包、外置/微软账户、游戏内语言均未在 Windows 实测**。

## 2. 分阶段顺序（更新版）

> 优先级按用户最新决定：**外置账户 + 皮肤是皮肤功能优先项（V3），离线 PNG 皮肤降级为可选/不做**；微软正版（V4）在后。

| 阶段 | 目标 | 主要内容 | 验证方式 | 外部依赖 |
|---|---|---|---|---|
| **阶段 0（当前）** | MVP 源码包在 Windows 跑通 | 装 Python → `run.bat` → 界面 → 装版本 → 离线用户名 → 启动；自检.bat | 用户 Windows 实机反馈日志/截图 | 网络下载 pip 依赖与 MC 文件；本地 Java |
| **阶段 1（V2 深化）** | 日常使用更完整 | 完整 BMCLAPI 库/资产/runtime 加速；代理与下载并发/断点重试；崩溃报告自动收集；存档/截图管理界面；实例图标/分组；深浅色主题与玻璃美化；mrpack `index.files` 补全；CurseForge API Key 接入；启动器自更新检查 | 每轮在 Windows 实测一个功能点，回传日志 | Modrinth/CurseForge（CF 需 Key）、BMCLAPI、Mojang |
| **阶段 2（V3 外置账户 + 皮肤，优先）** | 皮肤站登录与游戏内皮肤 | **登录/刷新/令牌保存/启动参数已接入代码与 mock**；后续补 token 加密存储（Windows DPAPI/keyring）、agent jar 下载/缓存与 API 根预取、皮肤预览（启动器内）、启动注入与游戏内生效、联机服务端配置指引 | 用户提供皮肤站地址/账号/agent jar；单人先验，联机需服务端配合 | 皮肤站 Yggdrasil API、authlib-injector、（联机）服务端 online-mode |
| **阶段 3（V4 微软正版 + 正版皮肤）** | 正版登录与 Mojang 皮肤 | **mclib 授权码+PKCE 登录/刷新、令牌保存和启动接入已完成代码与 mock**；后续补 Azure 应用注册指引、令牌加密、`GET /minecraft/profile`、`POST /skins` 换肤（classic/slim）、披风、正版与外置账户并存切换 | 用户提供微软账号与 Azure 应用；正版拥有情况验证 | Microsoft/Xbox/Minecraft Services、Azure 应用 |
| **阶段 4（打包发布，可选）** | 尽量接近“解压即用” | Windows 上 PyInstaller 打包 exe（或 CI 构建）；tkinter/依赖/路径/杀毒误报排查；首次运行引导 | 干净 Windows 虚拟机/电脑实测 | Windows 构建环境；代码签名（可选） |

### 2.1 V3 外置账户实现方案（登录链路已接入，皮肤与安全存储待补）

- **当前实现**：`config.auth.accounts[]` 中 `mode="external"`，字段 `id/name/uuid/skin_url/model/cape_url`；`config.auth.external` 存 `server_url/username/agent_jar/profile_uuid/access_token/client_token/user_properties`。密码只在登录请求内存中使用，不写入配置；但 token 当前仍为明文，后续需接入 Windows DPAPI/keyring。
- **登录流程（Yggdrasil，以所用皮肤站文档为准）**：
  1. `POST {server}/auth/authenticate`（用户名+密码）→ accessToken、selectedProfile/availableProfiles；
  2. 有 selectedProfile 直接用，否则从 availableProfiles 选角色；
  3. 启动前 `POST {server}/auth/validate`；失效则 `/auth/refresh`，再失效则重新登录；
  4. `GET {server}/sessions/minecraft/profile/<uuid>` 取皮肤/披风 URL 与模型。
- **启动组装**：
  - JVM 参数：`-javaagent:{agent_jar}={api_root}`，可选 `-Dauthlibinjector.yggdrasil.prefetched={Base64(API 元数据 JSON)}`；
  - 游戏参数：`--username`、`--uuid`（无横线）、`--accessToken`、`--userProperties`（属性 JSON 或 `{}`）、`--userType=mojang`；
  - mclib 8.0 命令模板把 `user_type` 硬编码为 `msa`、`user_properties` 硬编码为 `{}`，因此 `launcher/external_auth.py::apply_external_to_command` 在命令列表生成后做后处理替换。
- **服务端配合**：联机服务器 `server.properties` 设 `online-mode=true` 并在 `-jar` 前加同一 agent；代理端（BungeeCord/Velocity）online-mode=true 且加 agent，后端子服 online-mode=false 且同样加 agent。仅客户端配置而服务端未配置则无效。
- **来源**：authlib-injector <https://github.com/yushijinhun/authlib-injector>、下载站 <https://authlib-injector.yushi.moe/>；LittleSkin 手册 <https://manual.littleskin.cn/yggdrasil/>、客户端 <https://manual.littlesk.in/yggdrasil/client>、服务端 <https://manual.littleskin.cn/yggdrasil/authlib-injector>；启动器接入社区文档 <https://authlib.angelic.industries/>。
- **不确定项**：Yggdrasil 路径与字段来自社区文档/皮肤站手册，未直接抓取 authlib-injector 官方 wiki 规范页；不同皮肤站前缀/字段可能不同，V3 以实际响应为准。

### 2.2 V4 微软正版与正版皮肤方案（登录链路已接入，皮肤待补）

- **当前实现**：GUI 已使用 mclib `get_secure_login_data/parse_auth_code_url/complete_login/complete_refresh` 完成授权码 + PKCE 登录、回调解析、令牌保存、账户切换和启动 options 接入；浏览器/本地回调授权码 → XBL → XSTS → `login_with_xbox` → Minecraft accessToken/refreshToken 的底层流程由 mclib 封装。mclib 8.0 未直接提供设备码流程；UI15 已在 `launcher/ms_auth.py` 自建设备码请求/轮询与 Minecraft profile 交换，授权码 + PKCE 链路仍保留为备用。
- **合规**：需自行注册 Azure 应用（client_id/redirect_uri）；公共客户端 + PKCE 可行，但应用注册与条款自行评估；不得使用他人 client_id、不得共享账号。
- **正版皮肤**：`GET https://api.minecraftservices.com/minecraft/profile`；`POST /minecraft/profile/skins`（JSON `{url,variant}` 或 multipart `variant=classic|slim` + PNG）；`DELETE /minecraft/profile/skins/active`；披风 `PUT/DELETE /minecraft/profile/capes/active`；请求头 `Authorization: Bearer <token>`。
- **来源**：<https://minecraft.wiki/w/Minecraft_Wiki:Projects/wiki.vg_merge/Mojang_API>、<https://minecraft-launcher-lib.readthedocs.io/en/latest/tutorial/microsoft_login.html>、<https://wiki.vg/Microsoft_Authentication_Scheme>、<https://docs.microsoft.com/en-us/azure/active-directory/develop/quickstart-register-app>。

### 2.3 V2 版本/实例/模组/Java 深化

- **版本**：当前官方 manifest + BMCLAPI 清单回退；安装仍走 mclib 官方链路。完整镜像需对库/资产/runtime 域名做 URL 改写或 monkeypatch（脆弱，需逐版本验证），放 V2 深化。
- **实例**：已支持独立目录与复制/重命名/删除；补实例图标、分组、存档/截图专门界面。
- **模组**：Modrinth 已通；CurseForge 需 API Key；补依赖自动安装、加载器匹配校验、卸载与备份联动。
- **Java**：探测/手动选择/版本提示已做；自动下载 runtime 封装已写但未实测，需在 Windows 验证 mclib `runtime.install_jvm_runtime`。
- **整合包**：mrpack 导入已走 mclib；导出 mrpack 当前为 overrides 方式（`index.files=[]`），补全下载 URL/sha1 才能被其他启动器自动下载；CF 导出需额外元数据/API，不承诺。

## 3. 时间粗估（非开发承诺）

> 以下按“零基础用户在 Windows 上配合测试、每轮反馈”的节奏估算，单位为**粗略阶段**，不是精确工期；网络、排错、账号/服务端配合会显著影响实际时长。

| 事项 | 谁来做 | 粗略时间预期 | 说明 |
|---|---|---|---|
| 云端代码/文档/打包（本次已完成） | 云端开发 | 已完成静态检查、import/逻辑冒烟、Modrinth 只读联调与 zip 打包；**不含 Windows 实测** | 见第 6 节信心指数；GUI 因云主机无稳定显示环境未实跑 |
| 用户 Windows 首次跑通（装 Python、装依赖、下载 MC 文件、启动） | 用户 | **约 30 分钟–数小时**（网络好可能更快，游戏文件数 GB 可能更久） | 取决于 pip/Mojang/镜像速度与 Java 情况；排错另计 |
| 阶段 1（V2 深化：镜像/代理/崩溃/存档/主题/整合包补全） | 云端开发 + 用户每轮实测 | **数天到数周** | 功能点多，且每项都要 Windows 反馈；镜像与下载链路排错不确定 |
| 阶段 2（V3 外置账户 + 皮肤） | 云端开发 + 用户提供皮肤站/agent/服务端 | **数天到数周** | 皮肤站字段差异、agent 下载、服务端 online-mode 与联机联调是主要不确定项 |
| 阶段 3（V4 微软正版 + 正版皮肤） | 云端开发 + 用户提供 Azure/微软账号 | **数天到数周** | Azure 注册、回调/PKCE、令牌加密、皮肤 API 与正版拥有验证 |
| 阶段 4（Windows exe 打包） | 需 Windows 环境 | **半天到数天**（不含反复排错） | Linux 不能直接产出可运行 Windows exe；PyInstaller + tkinter/依赖/路径/杀软误报需实测 |

**为什么不能给精确分钟/天数**：本工程无法在云端运行 Windows GUI、下载游戏文件或连接用户的皮肤站/微软账号；每轮“改代码 → 用户 Windows 复现 → 回传日志 → 再修”的循环时间不可控。

## 4. 哪些云端可完成，哪些必须用户在 Windows 实测

| 类别 | 云端 Linux 可完成 | 必须用户 Windows / 外部环境完成 |
|---|---|---|
| 代码与文档 | 编写、`py_compile`、mclib 源码/端点核对、打包 zip | — |
| 依赖安装 | 可在 Linux 做 import 级冒烟（不代表 Windows 行为） | `run.bat` 建 venv、pip 安装、tkinter 运行 |
| GUI 界面 | 无法显示/点击（headless） | 窗口布局、按钮、中文显示、主题、弹窗 |
| 版本/游戏下载 | 可测清单端点与部分 API 可达性 | 真实下载 MC 版本/库/资产/natives/runtime、校验与安装 |
| Java | 可核对 mclib runtime 接口 | 本地 Java 探测、`java.exe` 选择、游戏启动 |
| 启动进程 | 无法启动 Windows 游戏进程 | Popen 启动、日志流、停止、退出码、崩溃 |
| 模组/整合包 | 可核对 Modrinth API 与 mclib mrpack 源码 | 真实下载、安装、加载器匹配、导入导出在其他启动器验证 |
| 外置登录/皮肤 | 可写骨架与参数组装、核对公开文档 | 皮肤站账号、agent jar、Yggdrasil 联调、服务端配置、皮肤生效 |
| 微软正版 | 可核对 mclib 登录源码与端点 | Azure 应用、微软账号、OAuth 回调、正版皮肤 API |
| exe 打包 | **不能直接产出 Windows exe**（交叉编译/Wine 风险高，未验证） | Windows 上 PyInstaller 或 CI 构建与干净机测试 |

## 5. 最快路径建议

1. **先拿到 MVP 源码包在 Windows 跑通**：装一次 Python 3.10+ → 解压到非中文路径 → 双击 `run.bat` → 自检 → 选版本安装 → 填离线用户名 → 启动。
2. **只反馈第一个卡点**：把 `自检.bat` 输出或启动页日志/截图发回，先让离线启动闭环可用，不要等所有功能一次做完。
3. **闭环稳定后再按阶段迭代**：先 V2 日常体验（镜像/崩溃/存档/整合包），再 V3 外置账户+皮肤（用户优先项），最后 V4 微软正版；exe 打包放到功能稳定后。
4. **不要在 V1/MVP 硬写外置或微软登录**：当前只保留 `auth.mode` 扩展点与参数骨架，避免未联调代码堆积；V3/V4 按真实账号/服务端逐轮接入。

## 6. 信心指数（2026-12-21）

| 结论维度 | 信心指数 | 说明 |
|---|---|---|
| mclib 8.0 安装/启动/加载器/mrpack 签名与端点 | **中高（约 80%）** | 以解包源码逐函数核对；但库行为随版本变化，且未实际运行 |
| 本工程 Python 代码语法与模块接线 | **中高（约 75%）** | 已通过 py_compile、pyflakes clean、12 模块 import、纯逻辑冒烟 ALL_PASS、GUI `self` 属性/AST 核对、Modrinth 搜索+版本只读联调；但 GUI 控件实例化因云主机 Xvfb/XCB 不稳定未实跑，仍可能有运行时问题 |
| Windows 零基础一键脚本（run.bat/自检） | **中低（约 55%）** | 脚本逻辑按常见情况编写，但未在真实 Windows 执行；编码/路径/商店别名可能出问题 |
| 离线启动在用户 Windows 实际跑通 | **低（约 40%）** | 云端无法验证 GUI、下载、Java、进程与游戏启动 |
| V3 外置登录/皮肤可按骨架落地 | **中低（约 50%）** | 公开文档与社区方案较充分，但皮肤站字段/agent/服务端联调未验证 |
| V4 微软登录/正版皮肤可落地 | **中（约 60%）** | mclib 封装与 Mojang 端点资料较可靠；Azure 注册、令牌存储与账号拥有需实测 |
| “解压即可测 / exe 零安装” | **低（约 20%）** | 当前是“装一次 Python 后双击 run.bat”；exe 需 Windows 打包，未验证 |

> 偏低项已专门标注：Windows 实机、run.bat 真实执行、外置/微软联调、exe 打包均不能在云端保证；所有数字/端点/函数名以官方文档或 mclib 源码为准，不确定处已在 `FEATURES.md` 与本文件标注。

## 7. 2026-12-21 ui5/topnav 批次边界（后续计划不代表本轮已完成）

本轮按用户最新要求暂停模组/光影/地图/资源下载等完整功能扩展，只完成顶部一级分类、页面内二级分类框架、首页与视觉收敛、个性化、整合包导入导出收敛和现有启动链路稳定。

后续仍按小步迭代，建议顺序保持为：

1. **模组管理深化**：本地模组列表、启用/禁用、删除、安装本地 jar；既有 Modrinth 在线搜索安装继续保留并做 Windows 实测。
2. **光影/着色器管理**：本地光影包列表、启用/禁用、删除、打开目录。
3. **地图/存档管理**：本地存档列表、打开存档目录、复制/备份/删除。
4. **资源包与皮肤**：资源包启用与本地管理；皮肤预览、外置/正版皮肤后续接入。
5. **版本下载安装与 Java 管理**：真实 Windows 下载/安装、Java 自动探测与 runtime 下载验收。
6. **实例备份恢复**：备份/恢复 UI 与白名单、存档可选范围、恢复前确认。
7. **账户/外置登录**：外置登录代码链路已接入；后续做真实皮肤站联调、令牌安全存储、agent jar 缓存与皮肤注入；微软登录代码链路已接入，后续做 Azure/Windows 实机验收与正版皮肤。
8. **日志与故障排查**：自动日志文件、崩溃报告解析、一键收集诊断包。
9. **Windows 打包**：PyInstaller/Inno Setup 实机构建、干净 Windows 虚拟机验收。

以上第 1–9 项在 `FEATURES.md` 中均按“已实现/部分实现/仅预留/未实现”标注；本轮资源页只保留分类框架和现有入口，不得在交付说明中写成已可下载或已可管理。

## 8. 2026-12-21 第六批边界：账户链路、版本缓存、游戏内中文

本轮在 ui5/topnav 基础上继续收口，不把下一版资源管理功能提前标成完成：

1. **首页布局**：固定 `1440×900`；左侧顺序为正版/离线/外置账户入口 → 头像 → 账户名称/状态 → 启动游戏与版本摘要 → 版本选择/版本设置；右侧为状态网格、7 个资源快捷入口和日志区。
2. **账户链路**：离线账户已端到端接入启动；外置 Yggdrasil 登录/刷新/令牌保存/启动参数后处理已接入；微软授权码 + PKCE 登录/刷新/令牌保存/启动 options 已接入。真实皮肤站、Azure 应用、浏览器授权、Windows 游戏启动仍需实机验证。
3. **安全存储**：密码不写入配置且不进入日志，日志/命令预览/错误提示已脱敏；但 token 仍明文保存在 `config.json`，Windows DPAPI/keyring 加密是下一阶段必做项。
4. **版本加载**：进入版本页或手动刷新时显示加载状态，后台线程拉取；本地缓存按源隔离、TTL 600 秒、原子写入；请求代次防止旧结果覆盖；失败显示中文错误和重试；首页启动只读缓存，不主动远程拉清单。
5. **游戏内中文**：启动前静态写入实例 `options.txt` 的 `lang=zh_cn`，保留原文件其他设置并备份；开关持久化；不硬塞 mclib 不支持的 `--lang`；语言资源缺失时明确提示，不阻断启动。
6. **验证**：Linux 无头环境已通过 `py_compile`、UI 冒烟、账户/启动/版本缓存/语言配置 mock 回归和 Xvfb 截图；这些结果不能替代 Windows 实机验收。
7. **下一阶段建议顺序**：先在 Windows 验证离线启动与 `options.txt` 中文，再联调外置/微软账户；随后做 token 加密、皮肤拉取、资源启用禁用、存档管理和 Windows exe 打包。

## 9. 2026-12-21 第七批边界：紧凑 UI、资源导入、模组更新、渲染/性能

1. **窗口与品牌**：默认固定 `1180×720`，旧大屏尺寸自动迁移；启动器名称仍为 `MC 启动器（暂名）` 占位，集中在 `launcher.config.APP_NAME`，定名后只改常量。
2. **首页与导航**：顶部保留七个一级分类和“更多”，不新增顶部版本快捷入口、不放账户按钮组；首页左侧按“登录方式 → 头像 → 账户名/状态 → 内联登录面板 → 启动/版本摘要”排列，右侧突出资源中心七分类。
3. **视觉**：默认墨蓝炭灰 + 暖白卡片 + 少量草方块绿强调；统一自研图标和草方块几何图标；不复制第三方启动器商标、图标、截图、配色组合或素材。
4. **资源与模组**：新增旧启动器本地资源导入向导（多实例发现、七类扫描、哈希去重、冲突策略、报告）；新增模组更新检查、兼容过滤、备份、替换和失败回滚框架；来源不明 jar 不猜测更新，自动替换默认关闭。
5. **渲染与性能**：滚动背景改为 Canvas 图元，切页/滚动/分类/账户/主题/透明度变化后主动重绘；无悬停懒加载；网络请求后台化，资源切分类只扫描当前分类，版本页先显示缓存。
6. **验证**：Linux Xvfb 下 `compileall`、GUI 冒烟、账户回归、资源/模组测试、渲染回归和性能冒烟均通过；截图覆盖首页、版本、资源和账户页。这些结果不能替代 Windows DPI、合成器、真实网络、账户服务和游戏启动验收。
7. **下一阶段建议顺序**：Windows 实机复测紧凑窗口/DPI/滚动文字与流畅度 → 离线启动和 `options.txt` 中文 → 外置/微软真实联调 → token 加密 → 资源启用禁用/皮肤/存档管理 → Windows exe 打包。

## 10. 2026-12-22 最新迭代优先级（以用户最新口径为准）

> 本节优先级覆盖此前“先做大设置页重构”的讨论顺序。当前修复版仍优先完成并打包，后续功能不得阻塞当前 zip 交付。

1. **第一优先级：当前修复版**
   - 切页/滚动自动布局与重绘；
   - 标准、性能/低配、兼容/强制刷新、轻量列表四种渲染模式及持久化；
   - 游戏版本专用下载目录、盘符/自定义目录、权限与剩余空间检查、持久化；
   - 微软正版简洁登录入口、验证码/设备码弹窗、自动复制/打开浏览器/轮询、授权码备用流程；
   - 首页版本选择/版本设置入口与账户区收敛；
   - Pillow/tkinterdnd2 自动安装、重新 import 验证和必需/可选依赖自检区分；
   - 背景、音乐、版本下载折叠、资源分类、离线账户、启动/停止、日志、Java/内存、版本缓存等既有功能回归；
   - 打包新 zip、外发链接、运行步骤、云端 mock/静态验证项和 Windows 实机待验证项。

2. **第二优先级：下一版第一批，优先做“最优补的”一组**
   - **下载中心**：下载队列、进度条、速度、剩余时间、暂停/取消、失败重试、最终路径；
   - **版本实例管理**：实例/版本列表、加载器、游戏目录、最后启动时间、打开文件夹、重命名、复制、删除、导出/导入、右键菜单；
   - **启动前检查与崩溃日志**：Java、游戏版本、加载器、依赖文件、磁盘空间、目录权限检查；日志分级、搜索、复制、保存；游戏崩溃报告和可读原因。
   - 建议拆成三个小分区逐步实现，但作为下一版最先推进的一组。

3. **第三优先级：设置页重构及其他后续分区**
   - 设置页重构：顶部去掉“账户”，“个性化”移入设置内部，资源页保持不动；设置分区包含下载、社区资源、辅助功能、个性化、账户/登录、Java/内存、高级、关于；
   - Mod/资源管理；
   - 账户与皮肤收尾；
   - 备份迁移；
   - 启动器自更新；
   - 外置登录真实联调。

## 11. 2026-12-22 UI15 小流程修正状态

UI15 不改变上述后续优先级，只在 UI14 核心修复版上完成两项同包小增强：

1. **安装顺序**：版本条目点“安装” → 加载器选择窗口 → 点加载器“安装” → 目录确认窗口 → 确认目录 → 开始下载安装；取消/返回路径不启动安装，目录校验复用 UI14 `disk_utils` 与配置持久化。
2. **微软登录弹窗**：确认后获取设备码、复制验证码、打开浏览器、轮询等待；保留复制/重开/刷新/取消和授权码备用；刷新使用 generation 代次隔离旧轮询，取消会停止轮询并清理状态。

UI15 已通过云端无头 mock、编译和截图；真实微软授权、浏览器/剪贴板、磁盘权限、真实下载安装和 Windows DPI 重绘仍需实机验证。下载中心、版本实例管理、启动前检查/崩溃日志仍属于下一版第一批，不混入 UI15 zip。

## 12. 2026-12-22 UI16 微软设备码协议补强状态

UI16 不改变后续优先级，只在 UI15 基础上收敛微软登录主流程并补齐官方设备授权协议：

1. **设备码主流程**：固定使用 `https://login.microsoftonline.com/common/oauth2/v2.0/devicecode` 与 `/token`；请求 `client_id`、`scope`，轮询使用 `grant_type=urn:ietf:params:oauth:grant-type:device_code`、同一 `client_id` 和初始 `device_code`。
2. **UI 收敛**：主弹窗只保留 `client_id` 配置和设备码控件；不新增 tenant 输入框，不在设备码弹窗展示 redirect_uri/授权码备用入口。旧授权码 + PKCE 模块保留在代码和设置页，但不是设备码弹窗并列主入口。
3. **轮询与状态**：覆盖 `authorization_pending`、`slow_down`、`authorization_declined`、`bad_verification_code`、`expired_token`；刷新/取消使用 generation 与取消事件隔离旧轮询。
4. **MC 登录后续**：成功 token 后继续复用 Xbox Live/XSTS/Minecraft/profile 交换和账户保存，不能只拿到 MSA access_token 就宣称 MC 登录成功。
5. **安装流程不回退**：UI15 的“加载器选择 → 目录确认 → 开始下载”顺序、UI14 目录校验/持久化和旧实例不迁移策略保持不变。
6. **验证**：UI16 协议 30 项、GUI 47 项、UI15 弹窗回归 37 项、UI15 安装流程 30 项、UI14 综合 54 项均通过；已生成安装两步和设备码初始/等待/错误截图。

仍需 Windows 实机验证：真实微软授权、浏览器/剪贴板、Azure 应用权限与 `common` 租户下 Xbox/Minecraft 交换兼容性、token 交换与 profile 保存、真实磁盘/下载安装。下载中心、版本实例管理、启动前检查/崩溃日志和设置页大重构仍不混入 UI16 zip。

## 13. 2026-12-22 UI17 首页渲染加固与资源拖拽导入状态

UI17 在 UI16 源码上增量交付，不覆盖 UI16/UI15/UI14 旧 zip，不回退官方设备码登录和安装两步流程。

1. **首页状态机**：启动/停止按钮只由 `self.proc` 状态驱动；未启动时启动按钮可用、停止按钮禁用且为中性灰；启动成功、退出、失败、刷新和重建后统一同步。
2. **首页渲染加固**：固定首页 Canvas 增加 `<Configure>`/`<Map>`/`<Visibility>` 轻量几何同步与补绘；渲染模式切换后只重建首页；首页刷新失败显示中文诊断提示，不允许一直空白。
3. **Windows 诊断**：新增 `launcher/diagnostics.py`，记录 Tk patchlevel、缩放、DPI、Pillow、tkinterdnd2、背景配置、首页控件映射/尺寸、按钮状态、阶段耗时和异常堆栈；`main.py --check` 输出渲染环境报告，`run.bat` 提示日志位置。
4. **模组拖拽**：模组页支持 `.jar`、含模组 `.zip`、模组文件夹拖入；校验目标实例后复用 `resource_import.import_items()` 安装到 mods 目录并刷新列表；`tkinterdnd2` 缺失时保留点击选择。
5. **整合包拖拽**：整合包信息卡支持 `.mrpack`/`.zip`/文件夹拖入，复用现有 `on_import_modpack()` 链路；URL、缺失路径、不支持类型和多文件场景均有明确提示。
6. **验证**：UI17 专项 66 项通过；UI16 协议 30 项、UI16 GUI 47 项、UI15 安装 30 项、UI15 弹窗 37 项、UI14 综合 54 项通过；已生成无头首页和拖拽区截图。

仍需 Windows 实机验证：Tk 9.0/DPI 下首页真实绘制与根因、兼容模式重建效果、真实 tkinterdnd2 拖拽/解压/安装、中文和空格路径、微软授权与游戏启动。本轮不替换 PyQt/WebView2，不重做设置页，不内置第三方模组或整合包文件。
