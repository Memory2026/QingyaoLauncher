# Qingyao 在 macOS 上的适配说明

这份工程原本是给 Windows 写的（`run.bat`、`%APPDATA%`、`D:\Qingyao\游戏版本`、`cmd`/PowerShell、
`ctypes.windll` 那一套）。本次把它改成 **Windows + macOS 双平台**，macOS 侧已在本机实机跑通。

实测环境：macOS 26.5（arm64，Apple Silicon）/ Python 3.13.3 / PySide6 6.12.1 / Qt 6.12.1。

## 怎么启动

| 方式 | 说明 |
| --- | --- |
| 双击 `Qingyao.app` | 最像普通 Mac 应用：有 Dock 图标、菜单栏名字是 Qingyao。第一次缺依赖会自动开「终端」装好再启动 |
| 双击 `启动.command` | 打开终端跑 `run.sh`：建 `.venv` → 装依赖 → 进 Qt 界面（能看到全部日志，排查问题用这个） |
| `./run.sh` | 终端里直接跑，等价于 Windows 的 `run.bat` |
| `./run.sh --check` 或双击 `环境自检.command` | 只做环境自检，报告写到 `logs/自检报告.txt` |
| 双击 `安装依赖.command` | 只装 / 修依赖，不进界面 |

第一次运行会创建 `.venv` 并下载 PySide6（约 260 MB），耐心等一次就好。

## 改了什么（按文件）

| 文件 | 改动 |
| --- | --- |
| `run.sh`、`启动.command`、`环境自检.command`、`安装依赖.command` | 新增：macOS 版 `run.bat`，逻辑一样（找 Python 3.10+ → 建 `.venv` → 装依赖 → 起界面），默认源失败自动切清华镜像 |
| `Qingyao.app/` | 新增：标准 macOS 应用包，图标由 `assets/logo/logo_head3d.png` 生成 `AppIcon.icns`；`Info.plist` 里带 `NSHighResolutionCapable`，Retina 下清晰 |
| `main.py` | Qt 起不来时不再盲回退 Tk（macOS 的 Python 一般没有 tkinter），改成打印中文原因 + 一条能照做的修复命令 |
| `launcher/config.py` | 配置目录跟平台走：macOS 用 `~/Library/Application Support/qingyao`；同时把早期版本写过的 `~/.config/qingyao` 当旧配置迁移源，设置不丢 |
| `launcher/java_detect.py` | 扫 macOS 的 `/Library/Java/JavaVirtualMachines`、`~/Library/...`、Homebrew 的 openjdk，并优先用 `/usr/libexec/java_home` 报的默认 JDK；`.jdk/Contents/Home/bin/java`、Mojang 自带 `jre.bundle` 都能递归找到 |
| `launcher/java_detect.py`（推荐逻辑） | 自动选 Java 改成「够用且最接近」：MC 1.20.1 要 17 就选 17，不再直接塞机器上最新的 Java 26（新版 JVM 更容易把老版本模组带崩） |
| `launcher/java_install.py` | 「自动安装 Java」支持 macOS：向 Adoptium 要 `os=mac` + `aarch64`/`x64` 的 tar.gz，解压到 `<启动器>/runtime/java-<大版本>` |
| `launcher/launcher.py` | 生成启动命令后补 macOS 必需的 `-XstartOnFirstThread`（LWJGL/GLFW 要求，PCL2、HMCL 也这么干；mclib 自己不补，缺了游戏窗口一出来就崩） |
| `launcher/ui_qt/home_page.py` | 首页 Java 一栏改为真实自动探测并显示路径；启动时若没手动指定 Java，按版本要求自动挑一个；离线表单调用 `form_layout.grow_fields`（macOS 默认不拉伸，输入框会缩成中间一小条，Windows 观感不变） |
| `launcher/ui_qt/form_layout.py` | 新增：`QFormLayout` 跨平台修补，离线登录和皮肤站登录窗口共用 |
| `launcher/ui_qt/theme.py`、`launcher/ui_qt/app.py` | 字体栈按平台注入：macOS 优先 `PingFang SC`（苹方），并设成应用默认字体，避免每次启动都报 `Missing font family "Sans Serif"` |
| `launcher/ui_qt/settings_page.py`、`versions_page.py`、`launcher/disk_utils.py` | 文案与示例路径按平台给：macOS 上默认游戏目录是 `~/Qingyao/游戏版本`，不再出现「D 盘」「D:\Qingyao\游戏版本」 |
| `launcher/music_folder.py` | 「打开音乐文件夹」在 macOS 用 `open`（参数数组，不怕路径里的空格/引号） |
| `launcher/media_keys.py` | 媒体键支持 macOS：走系统自带 `osascript`，「音乐」(Music) 或支持 AppleScript 的播放器可播放/暂停、上下曲；音量与静音走系统音量设置 |
| `launcher/updater.py` | 自动更新支持 macOS：写 `update.command`（等本进程退出 → `ditto`/`unzip` 覆盖 → 重新启动 → 删自己） |
| `launcher/branding.py` | 窗口/Dock 图标在 macOS 用 512×512 PNG（ico 只有小尺寸，Dock 上会糊） |
| `launcher/diagnostics.py` | 自检不再把 macOS 判成「无显示设备」：cocoa 平台插件名 `libqcocoa.dylib` 也纳入检查 |

## 与新版（r9.16）的合并

本工程以 **r9.16** 为底，保留了新版全部改进，再套 macOS 适配：

- 新版 LittleSkin 皮肤站登录（独立登录窗口、`/authserver/*` 正确路由、随包自带 `assets/authlib/authlib-injector-1.2.8.jar`、注册入口）；
- 新版首页「登录方式以用户所选为准」的修复（以前有离线账户时点外置登录会被弹回离线表单）；
- 新版首页卡片高度按真实行高合计的布局修复（外置表单不再被裁）。

实测：外置账户的启动命令里 `-javaagent:.../authlib-injector-1.2.8.jar=https://littleskin.cn/api/yggdrasil`
与 `-XstartOnFirstThread` 同时存在，`--userType` 正确改成 `mojang`。

## 已验证 / 未验证

已验证（本机实机，不是「理论适配」）：

- Qt 界面在真实 cocoa 窗口下正常显示，Retina 2× 渲染清晰，六个一级页面和底部下载中心都能打开；
- `--check` 环境自检跑通，真实平台探测判定为 cocoa 可用；
- Java 自动探测找到本机 8 / 17 / 21 / 22 / 25 / 26，MC 1.20.1 自动选中 Java 17（不是最新的 26）；
- 原版 1.20.1 真实启动：窗口 1708×960，`Backend API: Apple M4 GL 4.1 Metal`，
  `OpenAL initialized on device CoreAudio Default`、`Sound engine started`，
  进入并保存了存档，之后干净退出（日志末尾 `Stopping!`，退出码 0）。
  启动命令里确实带了 `-XstartOnFirstThread`，没有它 LWJGL 在 macOS 上会直接崩。

限制（如实说明）：

- **旧 Tk 界面在 macOS 上不可用**：Homebrew 的 Python 默认不带 `_tkinter`。macOS 只有 Qt 一套界面（Qt 就是这个项目的主线界面，功能完整）。
- **媒体键**只对「音乐」(Music) 和响应 AppleScript 的播放器有效，第三方播放器（网易云、QQ 音乐等）可能没反应；不像 Windows 那样能拦全局媒体键。
- **自动更新**是脚本替换，没有做 Apple 签名 / 公证，下载来的更新包第一次打开要在「系统设置 → 隐私与安全性」里放行。
- `.bat`、`installer.iss`、`mc_offline_launcher.spec` 这些 Windows 打包脚本原样保留，macOS 不需要它们；要打正式 dmg/pkg 得另外签名，本工程没带签名证书。
- 没有做 App Store 沙盒，也没有内置 Java / 游戏文件——Java 和游戏都是本机现有的或用启动器自己的下载功能装的。
- 依赖库 `minecraft-launcher-lib` 下载游戏资源是**单连接**的，国内直连 Mojang 资源会很慢（本机实测约 3–5 MB/分钟）；想快就在设置里换下载源，或者装完一次重复用同一目录。
- 装原版时 `minecraft-launcher-lib` 会顺手把 Mojang 自带 JRE 也下一份到 `runtime/`（即使系统已经装了 Java），这是库的既定行为，不影响用系统 Java 启动。

## Windows 兼容性

这次适配是「加分支」不是「换平台」：所有 Windows 分支都原样保留，没有删任何 Windows 代码。

| 位置 | Windows 行为 |
| --- | --- |
| `run.bat` / `安装界面依赖.bat` / `自检.bat` / `installer.iss` / `*.spec` | 未改动，仍是 Windows 的启动与打包入口 |
| `launcher/updater.py` | `apply()` 在 `nt` 上仍走原来的 `update.bat`（tasklist 等待 + PowerShell 解压 + 重启） |
| `launcher/java_detect.py` | 扫描目录、`javaw.exe` 命名、`resources` 逻辑不变；只是排序多了「同版本优先真实 JDK 而不是 `/usr/bin/java`」，Windows 上不命中 |
| `launcher/java_install.py` | `os=windows` + zip 解压分支不变，只是新增了 mac 的 tar.gz 分支 |
| `launcher/media_keys.py` | `available()` 在 Windows 上仍走 SMTC + `ctypes.windll`，mac 分支不参与 |
| `launcher/music_folder.py` | Windows 仍用 `os.startfile` |
| `launcher/launcher.py` | `apply_platform_jvm_args()` 非 darwin 直接 return，不加任何参数 |
| `launcher/ui_qt/theme.py` | 非 darwin 字体栈仍是「微软雅黑 UI → 微软雅黑 → 苹方 → Noto」原顺序 |
| `launcher/ui_qt/app.py` | 只有 darwin 才设苹方默认字体 |
| `launcher/diagnostics.py`、`check.py`、`disk_utils.py`、`settings_page.py` 等文案 | 全部 `if sys.platform == "darwin"` 分支，Windows 输出与 r9.16 原文一致 |
| `launcher/ui_qt/form_layout.py` | 表单字段拉伸两个平台都生效——Windows 上原本就是拉伸，观感不变 |

**对两个平台都生效的行为变化只有一处**：自动选 Java 从「挑最高版本」改成「在够用的里面挑最接近的」
（MC 1.20.1 要 17 时，机器上同时有 17 和 21 就选 17）。这是修 bug，不是平台差异。

未做 Windows 实机验证（这台机器是 macOS，手上没有 Windows 环境）；判断依据是分支隔离 + 静态对照 +
`python -m compileall`。在 Windows 上第一件事先双击 `自检.bat`，看「必需依赖 / 核心环境」是否全绿。

## 排错

- 界面没出来、终端里有报错：先跑 `./run.sh --check`，看 `logs/自检报告.txt` 的「Qt 环境」段。
- 提示缺 PySide6：`./.venv/bin/python -m pip install -r requirements-ui.txt`（或双击 `安装依赖.command`）。
- 游戏起不来：确认「设置 → Java」里显示的是 Java 17/21（不是 26），并且 `logs/launcher-*.log` 里没有 `UnsupportedClassVersionError`。
- 权限：`.command` 和 `.app` 都设了可执行位；如果把工程拷到别的机器上丢了权限，`chmod +x run.sh *.command Qingyao.app/Contents/MacOS/Qingyao`。
