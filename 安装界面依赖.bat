@echo off
chcp 936 >nul
setlocal EnableExtensions EnableDelayedExpansion
cd /d "%~dp0"
title 安装界面依赖（Qingyao Qt 界面 / PySide6）

echo ============================================================
echo   安装界面依赖：PySide6 6.12.1（Qt 界面，可选增强）
echo   只装到本目录的 .venv 里，不动你系统的 Python
echo   支持 Python 3.10 - 3.14；6.8.x 在 3.14 上装不上，本包已换掉
echo ============================================================
echo.

REM ---------- 1. 找 Python ----------
set "PYCMD="
where py >nul 2>nul && set "PYCMD=py -3"
if not defined PYCMD (
    where python >nul 2>nul && set "PYCMD=python"
)
if not defined PYCMD (
    echo [错误] 没有找到 Python。
    echo 请先安装 Python 3.10 或更高版本，安装时勾选 "Add python.exe to PATH"。
    echo 官方下载：https://www.python.org/downloads/
    echo.
    if not defined MC_DEPS_NO_PAUSE pause
    exit /b 1
)

%PYCMD% -c "import sys; raise SystemExit(0 if sys.version_info>=(3,10) else 1)"
if errorlevel 1 (
    echo [错误] Python 版本过低，需要 3.10 或更高版本。当前版本：
    %PYCMD% --version
    echo 请前往 https://www.python.org/downloads/ 下载新版后再双击本文件。
    echo.
    if not defined MC_DEPS_NO_PAUSE pause
    exit /b 1
)

%PYCMD% -c "import sys; raise SystemExit(0 if sys.version_info<(3,15) else 1)"
if errorlevel 1 (
    echo [错误] 当前 Python 版本太新，PySide6 还没有对应 wheel。当前版本：
    %PYCMD% --version
    echo 请改用 Python 3.10 - 3.14（推荐 3.12 / 3.13）后再双击本文件。
    echo.
    if not defined MC_DEPS_NO_PAUSE pause
    exit /b 1
)

REM ---------- 2. 用（或创建）工程自带的 .venv ----------
if not exist ".venv\Scripts\python.exe" (
    echo [信息] 还没有虚拟环境，正在创建 .venv（约 10 秒）...
    %PYCMD% -m venv .venv
    if errorlevel 1 (
        echo [错误] 创建虚拟环境失败。请确认当前文件夹可写，并尽量解压到非中文、无空格的路径。
        echo.
        if not defined MC_DEPS_NO_PAUSE pause
        exit /b 1
    )
)
set "VPY=%~dp0.venv\Scripts\python.exe"

REM ---------- 3. 探测 pip ----------
"%VPY%" -m pip --version >nul 2>nul
if errorlevel 1 (
    echo [错误] 这个虚拟环境里没有可用的 pip。
    echo 请先双击 run.bat 让它自动创建环境；仍不行就删除 .venv 文件夹后重试。
    echo.
    if not defined MC_DEPS_NO_PAUSE pause
    exit /b 1
)
echo [信息] 使用 Python：%VPY%
echo [信息] 当前 pip 版本（下面这一行）：
"%VPY%" -m pip --version

if not exist "logs" mkdir "logs"
set "UI_LOG=%~dp0logs\安装界面依赖.log"
set "UI_REQ=%~dp0requirements-ui.txt"

if not exist "%UI_REQ%" (
    echo [错误] 找不到 requirements-ui.txt，安装包可能不完整。
    echo 请重新解压完整压缩包后再试。
    echo.
    if not defined MC_DEPS_NO_PAUSE pause
    exit /b 1
)

REM ---------- 4. 已装就跳过 ----------
"%VPY%" -c "import PySide6" >nul 2>nul
if not errorlevel 1 (
    echo [信息] PySide6 已经装好了，不用重复安装。
    echo [信息] 直接双击 run.bat 就能用 Qt 界面。
    echo.
    if not defined MC_DEPS_NO_PAUSE pause
    exit /b 0
)

REM ---------- 5. 安装（显示进度 + 完整日志） ----------
echo.
echo [信息] 本虚拟环境的 Python 版本：
"%VPY%" --version
echo [信息] 开始安装 requirements-ui.txt 里锁定的 PySide6 6.12.1（Python 3.10-3.14 都有 abi3 wheel）。
echo        下载约 193 MB（4 个 wheel），装完占用约 630 MB 级，首次会比较慢。
echo        下面会滚动显示 pip 的下载进度，请不要关窗口。
echo        完整日志：%UI_LOG%
echo.
"%VPY%" -m pip install -r "%UI_REQ%" -i https://pypi.tuna.tsinghua.edu.cn/simple --log "%UI_LOG%"
if errorlevel 1 (
    echo.
    echo [信息] 清华镜像失败，换回官方源再试一次...
    "%VPY%" -m pip install -r "%UI_REQ%" --log "%UI_LOG%"
)

REM ---------- 6. 导入验证 ----------
"%VPY%" -c "import PySide6" >nul 2>nul
if errorlevel 1 goto :install_failed

echo.
echo [信息] 已安装版本（下面这一行）：
"%VPY%" -c "from launcher import ui_deps; print('PySide6', ui_deps.installed_pyside_version() or 'unknown')"
"%VPY%" -c "import sys; from launcher import ui_deps; v=ui_deps.installed_pyside_version(); print('[信息]', ui_deps.pyside_version_hint(v)); raise SystemExit(0 if ui_deps.pyside_version_support(v)=='ok' else 1)"
if errorlevel 1 (
    echo [警告] 装上的版本不在可用区间（6.11.3 - 6.12.x）内，Qt 界面可能异常。
    echo        可执行：.venv\Scripts\python.exe -m pip install -U -r requirements-ui.txt
    echo.
)

echo.
echo ============================================================
echo   安装完成：PySide6 已可用（Qt 界面是可选增强：首页/版本下载/下载中心可用，
echo   r8.1 起五页都是真页（首页/版本/模组·资源/外观/设置），默认界面就是 Qt 版。
echo   现在重新双击 run.bat 即可使用 Qt 界面。
echo ============================================================
echo.
echo [信息] 自动跑一次自检，确认【UI19 Qt 环境】变成可用...
echo.
set "MC_CHECK_NO_PAUSE=1"
call "%~dp0run.bat" --check
echo.
echo [提示] 上面报告最后一段【UI19 Qt 环境】应显示可用。
echo        若仍显示未安装，把 %UI_LOG% 发回即可排查。
echo.
if not defined MC_DEPS_NO_PAUSE pause
exit /b 0

:install_failed
echo.
echo ============================================================
echo   [错误] PySide6 没装上（详细输出已保存到下面这个文件）
echo   %UI_LOG%
echo ============================================================
echo.
call :explain
echo 你可以先双击 run.bat 用旧界面（功能完整），下次网络好了再双击本文件重试。
echo.
if not defined MC_DEPS_NO_PAUSE pause
exit /b 1

:explain
REM 按 pip 日志里的关键词给中文原因；匹配不到就给通用建议
set "HINT="
findstr /i /c:"No space left" /c:"Errno 28" /c:"not enough space" "%UI_LOG%" >nul 2>nul && set "HINT=磁盘空间不足：清理 C 盘或换到空间更大的分区后再试。"
if not defined HINT (
    findstr /i /c:"Permission denied" /c:"Access is denied" /c:"WinError 5" /c:"Errno 13" "%UI_LOG%" >nul 2>nul && set "HINT=权限不足：不要解压到 C:\Program Files 这类目录；试试右键以管理员身份运行。"
)
REM 版本不匹配必须先判：pip 的 "Could not find a version that satisfies" 绝大多数是
REM 当前 Python 没有对应 wheel，不是网络。以前把它归到网络分支，误导过用户。
if not defined HINT (
    findstr /i /c:"Could not find a version that satisfies" /c:"No matching distribution found" "%UI_LOG%" >nul 2>nul && set "HINT=版本不匹配（不是网络问题）：当前 Python 解释器没有匹配 requirements-ui.txt 的 PySide6 wheel。先看下面的 Python 版本；本包锁定 PySide6 6.12.1（abi3，Python 3.10 - 3.14 通用）。"
)
if not defined HINT (
    findstr /i /c:"Requires-Python" /c:"requires a different Python" /c:"is not supported on this platform" "%UI_LOG%" >nul 2>nul && set "HINT=Python 版本不支持：换 Python 3.10 - 3.14（推荐 3.12 / 3.13）。"
)
if not defined HINT (
    findstr /i /c:"Temporary failure in name resolution" /c:"ProxyError" /c:"timed out" /c:"Read timed out" /c:"Connection" /c:"SSL" "%UI_LOG%" >nul 2>nul && set "HINT=网络问题：连不上 PyPI 或镜像。检查网络/代理，或换个时间再试。"
)
if not defined HINT (
    findstr /i /c:"You are using pip version" /c:"pip is being invoked" /c:"not upgrade" "%UI_LOG%" >nul 2>nul && set "HINT=pip 太旧：先执行 .venv\Scripts\python.exe -m pip install --upgrade pip 再重试。"
)
if not defined HINT set "HINT=原因没认出来：把上面那个日志文件发回，我按真实报错继续修。"
echo [可能原因] !HINT!
echo.
echo [诊断] 本虚拟环境的 Python 版本：
"%VPY%" --version
echo [诊断] requirements-ui.txt 里的依赖行（下面这几行）：
findstr /v /c:"#" "%UI_REQ%"
echo [诊断] 已装 PySide6（没装会报错，属正常）：
"%VPY%" -c "from launcher import ui_deps; print(ui_deps.installed_pyside_version() or 'unknown')" 2>nul
echo.
exit /b 0
