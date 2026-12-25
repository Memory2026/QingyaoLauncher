# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller 打包配置（仅在 Windows 上由 build_exe.bat 调用）。

设计说明：
1. onedir 模式：产物为 dist/Qingyao/ 文件夹（exe + _internal），
   比 onefile 启动更快、便于 Inno Setup 打包，也便于排查 tkinter 问题。
2. console=False：窗口程序，不弹黑色控制台。若 exe 双击闪退，
   可临时把 console 改为 True 重新打包查看报错；或直接用源码 run.bat 运行看日志。
3. 不打包 config.json / instances / .venv / 游戏本体（Mojang 官方文件）。
   冻结后 launcher/config.py 的 project_root() 指向 exe 所在目录，
   用户数据（config.json、instances）写在 exe 同级，升级覆盖程序文件时不丢。
4. minecraft_launcher_lib 在代码中为函数内懒加载，这里显式收集子模块兜底；
   若打包环境未安装该库，collect_submodules 会失败，已用 try 保护，不影响打包本身。
"""

from PyInstaller.utils.hooks import collect_submodules, collect_data_files

block_cipher = None

hiddenimports = [
    "minecraft_launcher_lib",
    "requests",
    # UI19：Qt 界面层（PySide6 缺失时 main.py 会自动回退 Tk，因此这里是可选收集）
    "launcher.ui_qt",
    "launcher.ui_qt.app",
    "launcher.ui_qt.window",
    "launcher.ui_qt.home_page",
    "launcher.ui_qt.versions_page",
    "launcher.ui_qt.download_center",
    "launcher.ui_qt.placeholders",
    "launcher.ui_qt.workers",
    "launcher.ui_qt.images",
    "launcher.ui_qt.theme",
    "launcher.ui_qt.settings_page",
    "launcher.ui_qt.appearance_page",
    "launcher.branding",
]
try:
    hiddenimports += collect_submodules("minecraft_launcher_lib")
except Exception:
    pass

datas = [
    # logo 必须进包：窗口图标、导航品牌区、关于/启动页都从 assets/logo 读
    ("assets/logo", "assets/logo"),
]
try:
    datas += collect_data_files("minecraft_launcher_lib")
except Exception:
    pass

a = Analysis(
    ["main.py"],
    pathex=["."],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    # tkinter 仍需保留（--ui tk 回退与旧界面共存）；只排除测试相关模块。
    excludes=["tkinter.test", "unittest", "pytest"],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="Qingyao",
    debug=False,
    icon="assets/logo/logo_head3d.ico",
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="Qingyao",
)

# UI19 说明（PySide6 + PyInstaller）：
# - PySide6 自带官方 hook（PyInstaller/hooks/hook-PySide6*.py），会自动收集
#   platforms/qwindows.dll、styles、imageformats 等插件；不需要手写 binaries。
# - 代价是产物明显变大：onedir 下通常 +120~180 MB（Qt6 核心 + 插件 + 字体）。
# - 若只想发 Tk 版小包，可不安装 requirements-ui.txt，spec 会跳过 Qt 相关 hiddenimports
#   （缺失模块在 Analysis 阶段只是警告，不影响 Tk 版运行）。
# - 打包后务必在 Windows 实机验证：Qt 平台插件 qwindows 是否被收集、双击是否闪退、
#   DPI 1.333 下的字体清晰度。
# - UI19.1：build_exe.bat 第 5 步会校验 _internal\PySide6\Qt\plugins\platforms\qwindows.dll；
#   自检（自检.bat）会打印插件目录清单，exe 模式下也能看出插件是否齐全。
