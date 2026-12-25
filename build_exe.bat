@echo off
chcp 936 >nul
setlocal EnableExtensions
cd /d "%~dp0"
title MC离线启动器 - 一键打包 EXE

echo ============================================================
echo   MC 离线启动器 - Windows 一键打包（PyInstaller，onedir 模式）
echo   本脚本只能在 Windows 上运行；Linux / Mac 不能交叉编译 Windows exe
echo ============================================================
echo.

REM ---------- 1. 查找 Python 3.10+（优先 py 启动器，其次 python） ----------
set "PYCMD="
where py >nul 2>nul && set "PYCMD=py -3"
if not defined PYCMD (
    where python >nul 2>nul && set "PYCMD=python"
)
if not defined PYCMD (
    echo [错误] 没有找到 Python。
    echo 请先安装 Python 3.10 或更高版本，安装时务必勾选 "Add python.exe to PATH"。
    echo 官方下载地址：https://www.python.org/downloads/windows/
    echo.
    pause
    exit /b 1
)
%PYCMD% -c "import sys; raise SystemExit(0 if sys.version_info>=(3,10) else 1)"
if errorlevel 1 (
    echo [错误] Python 版本过低，需要 3.10 或更高版本。当前版本：
    %PYCMD% --version
    echo 请前往 https://www.python.org/downloads/windows/ 下载新版。
    echo.
    pause
    exit /b 1
)
echo [1/4] 使用 Python：
%PYCMD% --version
echo.

REM ---------- 2. 独立打包虚拟环境 .venv-build（不影响 run.bat 的 .venv） ----------
if not exist ".venv-build\Scripts\python.exe" (
    echo [2/4] 正在创建打包专用虚拟环境 .venv-build ...
    %PYCMD% -m venv .venv-build
    if errorlevel 1 (
        echo [错误] 创建虚拟环境失败，请确认 Python 安装完整、当前文件夹可写。
        pause
        exit /b 1
    )
)
set "BPY=.venv-build\Scripts\python.exe"

REM ---------- 3. 安装运行依赖与 PyInstaller ----------
echo [3/4] 安装依赖与 PyInstaller（首次需要联网，可能需要几分钟）...
"%BPY%" -m pip install --upgrade pip
"%BPY%" -m pip install -r requirements.txt pyinstaller
if errorlevel 1 (
    echo [提示] 默认 pip 源安装失败，正在尝试国内镜像（清华大学开源软件镜像站）...
    "%BPY%" -m pip install -r requirements.txt pyinstaller -i https://pypi.tuna.tsinghua.edu.cn/simple
    if errorlevel 1 (
        echo [错误] 依赖安装失败。请检查网络或代理后重新双击本脚本。
        pause
        exit /b 1
    )
)
echo.

REM ---------- 4. 执行 PyInstaller 打包 ----------
echo [4/4] 开始打包，产物在 dist\MC离线启动器\ 文件夹 ...
"%BPY%" -m PyInstaller --noconfirm --clean mc_offline_launcher.spec
if errorlevel 1 (
    echo.
    echo [错误] PyInstaller 打包失败，请把本窗口上方的红色错误信息截图反馈。
    pause
    exit /b 1
)

REM ---------- 5. Qt 平台插件校验（UI19.1：exe 闪退最常见原因就是缺 qwindows.dll） ----------
echo.
echo [5/5] 校验 Qt 平台插件是否被打进 dist（没装 PySide6 时跳过，属正常）...
set "QT_PLUGIN_OK="
if exist "dist\MC离线启动器\_internal\PySide6\Qt\plugins\platforms\qwindows.dll" set "QT_PLUGIN_OK=1"
if exist "dist\MC离线启动器\_internal\PySide6\plugins\platforms\qwindows.dll" set "QT_PLUGIN_OK=1"
if exist "dist\MC离线启动器\PySide6\Qt\plugins\platforms\qwindows.dll" set "QT_PLUGIN_OK=1"
if defined QT_PLUGIN_OK (
    echo [通过] qwindows.dll 已收集，Qt 界面可用。
) else (
    echo [提示] 没找到 qwindows.dll：说明打包环境没装 PySide6，产物将以 Tk 界面运行（功能完整）。
    echo        想发 Qt 版：先在该环境执行
    echo            ".venv-build\Scripts\python.exe" -m pip install -r requirements-ui.txt
    echo        再重新双击本脚本。装好后产物体积通常 +120~180 MB。
    echo        exe 若双击闪退，先在 cmd 里运行 dist 下的 exe，或把本窗口输出发回。
)

echo.
echo ============================================================
echo   打包完成！
echo   可执行文件：dist\MC离线启动器\MC离线启动器.exe
echo   注意：整个 dist\MC离线启动器 文件夹都要保留（exe 依赖同目录 _internal）。
echo   首次运行会在 exe 同目录自动生成 config.json 与 instances 文件夹。
echo   如需保留旧数据，请把旧目录里的 config.json、instances 复制到该文件夹后再启动。
echo ============================================================
echo.
pause
endlocal
