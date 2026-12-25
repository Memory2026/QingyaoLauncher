@echo off
chcp 936 >nul
setlocal EnableExtensions
cd /d "%~dp0"
title 安装可选依赖（Pillow / tkinterdnd2）

echo ============================================================
echo   安装可选增强依赖：Pillow（背景图）、tkinterdnd2（拖拽导入）
echo ============================================================
echo.

if exist ".venv\Scripts\python.exe" (
    set "VPY="%~dp0.venv\Scripts\python.exe""
) else (
    where py >nul 2>nul
    if not errorlevel 1 (
        set "VPY=py -3"
    ) else (
        where python >nul 2>nul
        if not errorlevel 1 (
            set "VPY=python"
        ) else (
            echo [错误] 未找到 Python。请先安装 Python 3.10 或更高版本，并勾选 Add python.exe to PATH。
            pause
            exit /b 1
        )
    )
)

if not exist "logs" mkdir "logs"
set "OPT_LOG=%~dp0logs\optional-install.log"

echo [信息] 使用 Python：%VPY%
%VPY% -m pip install --upgrade pip
if errorlevel 1 echo [警告] pip 升级失败，继续尝试安装可选依赖...

call :install_one Pillow PIL
call :install_one tkinterdnd2 tkinterdnd2

echo.
echo [信息] 重新导入验证...
%VPY% -c "import PIL, tkinterdnd2; print('Pillow', PIL.__version__); print('tkinterdnd2', getattr(tkinterdnd2, '__version__', '已安装'))"
if errorlevel 1 (
    echo [警告] 仍有可选依赖无法导入；核心启动器仍可运行，但背景完整格式或拖拽导入可能不可用。
    echo        完整日志：%OPT_LOG%
) else (
    echo [信息] 可选依赖导入验证通过。
)

echo.
pause
exit /b 0

:install_one
set "PKG=%~1"
set "IMPORT_NAME=%~2"
%VPY% -c "import %IMPORT_NAME%" >nul 2>nul
if not errorlevel 1 (
    echo [信息] %PKG% 已安装，跳过。
    exit /b 0
)
echo [信息] 正在安装 %PKG%（pip 输出会显示进度）...
%VPY% -m pip install %PKG% --log "%OPT_LOG%"
if errorlevel 1 (
    echo [错误] %PKG% 安装失败，完整日志：%OPT_LOG%
    echo        手动命令：%VPY% -m pip install %PKG%
    exit /b 0
)
%VPY% -c "import %IMPORT_NAME%" >nul 2>nul
if errorlevel 1 (
    echo [错误] %PKG% 安装命令已结束，但导入验证失败。
    echo        完整日志：%OPT_LOG%
    echo        手动命令：%VPY% -m pip install %PKG%
    exit /b 0
)
echo [信息] %PKG% 安装成功并可导入。
exit /b 0
