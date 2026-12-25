@echo off
chcp 936 >nul
setlocal EnableExtensions EnableDelayedExpansion
cd /d "%~dp0"
title Qingyao

echo ============================================================
echo   Qingyao（青瑶） - 首次运行自动创建虚拟环境并安装依赖
echo ============================================================
echo.

REM ---------- 1. 查找 Python（优先 py 启动器，其次 python） ----------
set "PYCMD="
where py >nul 2>nul && set "PYCMD=py -3"
if not defined PYCMD (
    where python >nul 2>nul && set "PYCMD=python"
)
if not defined PYCMD (
    echo [错误] 没有找到 Python。
    echo 请先安装 Python 3.10 或更高版本，安装时务必勾选 "Add python.exe to PATH"。
    echo 官方下载地址：https://www.python.org/downloads/
    echo.
    pause
    exit /b 1
)

REM ---------- 2. 检查 Python 版本 >= 3.10 ----------
%PYCMD% -c "import sys; raise SystemExit(0 if sys.version_info>=(3,10) else 1)"
if errorlevel 1 (
    echo [错误] Python 版本过低，需要 3.10 或更高版本。当前版本：
    %PYCMD% --version
    echo 请前往 https://www.python.org/downloads/ 下载新版。
    echo.
    pause
    exit /b 1
)

REM ---------- 3. 创建独立虚拟环境 .venv（不污染全局 Python） ----------
if not exist ".venv\Scripts\python.exe" (
    echo [信息] 正在创建虚拟环境 .venv ...
    %PYCMD% -m venv .venv
    if errorlevel 1 (
        echo [错误] 创建虚拟环境失败。
        echo 请确认当前文件夹可写，并尽量把工程解压到非中文、无空格的路径，例如 D:\MCLauncher。
        pause
        exit /b 1
    )
)
set "VPY=.venv\Scripts\python.exe"

REM ---------- 3.5 自检模式：run.bat --check ----------
REM 自检只读环境、不改环境：故意放在装依赖之前，避免"点自检先下 100-200MB"看起来像没反应。
if /I "%~1"=="--check" (
    if not exist "%~dp0logs" mkdir "%~dp0logs"
    echo [信息] 运行环境自检（不安装任何依赖，缺什么会写进报告）...
    echo.
    "%VPY%" main.py --check
    set "CHECK_RC=!errorlevel!"
    echo.
    echo ============================================================
    echo   自检结束：退出码 !CHECK_RC!（自检本身固定返回 0，便于看完报告）
    echo   完整报告：%~dp0logs\自检报告.txt
    echo   报告写入失败时看本窗口上方输出；把该文件发回即可排查。
    echo   默认界面：Qt 新界面（r8.1）；缺 PySide6 才会回退旧 Tk 界面
    echo ============================================================
    echo.
    if not defined MC_CHECK_NO_PAUSE pause
    endlocal
    exit /b 0
)

REM ---------- 4. 安装依赖（默认源失败后自动尝试清华镜像） ----------
echo [信息] 检查并安装依赖，首次运行可能需要几分钟，请耐心等待...
"%VPY%" -m pip install --upgrade pip
"%VPY%" -m pip install -r requirements.txt
if errorlevel 1 (
    echo [信息] 默认 pip 源安装失败，正在尝试国内镜像（清华大学开源软件镜像站）...
    "%VPY%" -m pip install -r requirements.txt -i https://pypi.tuna.tsinghua.edu.cn/simple
    if errorlevel 1 (
        echo [错误] 依赖安装失败。请检查网络或代理，也可手动执行：
        echo     "%VPY%" -m pip install -r requirements.txt
        echo.
        pause
        exit /b 1
    )
)

REM ---------- 4.5 可选增强依赖（Pillow / tkinterdnd2；失败不阻断核心启动） ----------
call :install_optional

REM ---------- 4.6 r8.1：默认界面就是 Qt，先把 PySide6 装进 .venv ----------
REM 以前这里跳过安装，结果 run.bat 默认进旧 Tk 界面，用户以为"改了半天没变化"。
REM 现在：不装依赖就装（装不进才回退 Tk，并在控制台大字说明原因）。
set "WANT_TK=0"
if /I "%~1"=="--ui" if /I "%~2"=="tk" set "WANT_TK=1"
if "!WANT_TK!"=="1" (
    echo [信息] 指定 --ui tk：本次使用旧 Tk 界面，跳过 PySide6 安装。
) else (
    call :ensure_pyside6
)

REM ---------- 6. 启动图形界面（默认 Qt 新界面） ----------
echo [信息] 启动启动器界面（默认 Qt 新界面 r8.1）...
echo [信息] 诊断日志目录：%~dp0logs（首页渲染/控件可见性/拖拽导入会写入最新 launcher-*.log）
"%VPY%" main.py %*
if errorlevel 1 (
    echo.
    echo [错误] 程序异常退出，错误码 %errorlevel%。
    echo 请把本窗口上方日志，或工程目录 logs 下最新 launcher-*.log 内容复制发回排查。
    echo.
    pause
)
endlocal
exit /b 0

:install_optional
REM 可选增强依赖：Pillow 负责背景图完整格式；tkinterdnd2 负责拖拽导入。
set "OPT_LOG=%~dp0logs\optional-install.log"
if not exist "%~dp0logs" mkdir "%~dp0logs"
call :ensure_optional_package Pillow PIL
call :ensure_optional_package tkinterdnd2 tkinterdnd2
exit /b 0

:ensure_optional_package
set "PKG=%~1"
set "IMPORT_NAME=%~2"
"%VPY%" -c "import %IMPORT_NAME%" >nul 2>nul
if not errorlevel 1 (
    echo [信息] %PKG% 已安装，跳过。
    exit /b 0
)
echo [信息] 正在安装可选依赖 %PKG%（pip 输出会显示进度）...
"%VPY%" -m pip install %PKG% --log "%OPT_LOG%"
if errorlevel 1 (
    echo [警告] %PKG% 自动安装失败，不影响启动器核心功能。
    echo        完整日志：%OPT_LOG%
    echo        手动命令："%VPY%" -m pip install %PKG%
    exit /b 0
)
"%VPY%" -c "import %IMPORT_NAME%" >nul 2>nul
if errorlevel 1 (
    echo [警告] %PKG% 安装命令已结束，但导入验证失败。
    echo        完整日志：%OPT_LOG%
    echo        手动命令："%VPY%" -m pip install %PKG%
    exit /b 0
)
echo [信息] %PKG% 安装成功并可导入。
exit /b 0

:ensure_pyside6
REM r8.1：Qt 界面依赖。已经在 .venv 里就跳过，否则装 requirements-ui.txt（钉死 6.12.1）。
set "QT_LOG=%~dp0logs\qt-install.log"
if not exist "%~dp0logs" mkdir "%~dp0logs"
"%VPY%" -c "import PySide6" >nul 2>nul
if not errorlevel 1 (
    echo [信息] PySide6 已安装，跳过。
    exit /b 0
)
echo [信息] 正在安装 Qt 界面依赖 PySide6（首次约 80-120MB，请耐心等待）...
"%VPY%" -m pip install -r requirements-ui.txt --log "%QT_LOG%"
if errorlevel 1 (
    echo [信息] 默认源失败，正在尝试国内镜像（清华大学开源软件镜像站）...
    "%VPY%" -m pip install -r requirements-ui.txt -i https://pypi.tuna.tsinghua.edu.cn/simple --log "%QT_LOG%"
    if errorlevel 1 (
        echo [警告] PySide6 安装失败，将回退旧 Tk 界面。
        echo        完整日志：%QT_LOG%
        echo        手动命令："%VPY%" -m pip install -r requirements-ui.txt
        exit /b 0
    )
)
"%VPY%" -c "import PySide6" >nul 2>nul
if errorlevel 1 (
    echo [警告] PySide6 安装命令已结束，但导入验证失败，将回退旧 Tk 界面。
    echo        完整日志：%QT_LOG%
    exit /b 0
)
echo [信息] PySide6 安装成功并可导入。
exit /b 0
