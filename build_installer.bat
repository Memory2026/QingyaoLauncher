@echo off
chcp 936 >nul
setlocal EnableExtensions
cd /d "%~dp0"
title MC离线启动器 - 生成 Windows 安装包

echo ============================================================
echo   MC 离线启动器 - 用 Inno Setup 生成安装程序（.exe 安装包）
echo   前置：先双击 build_exe.bat 生成 dist\MC离线启动器
echo ============================================================
echo.

REM ---------- 1. 检查 PyInstaller 产物 ----------
if not exist "dist\MC离线启动器\MC离线启动器.exe" (
    echo [提示] 未找到 dist\MC离线启动器\MC离线启动器.exe。
    echo 请先双击 build_exe.bat 完成打包，再运行本脚本。
    echo.
    pause
    exit /b 1
)

REM ---------- 2. 查找 Inno Setup 6 或 7 的 ISCC.exe ----------
set "ISCC="
for %%V in (7 6) do (
    if not defined ISCC if exist "%ProgramFiles(x86)%\Inno Setup %%V\ISCC.exe" set "ISCC=%ProgramFiles(x86)%\Inno Setup %%V\ISCC.exe"
    if not defined ISCC if exist "%ProgramFiles%\Inno Setup %%V\ISCC.exe" set "ISCC=%ProgramFiles%\Inno Setup %%V\ISCC.exe"
)
if not defined ISCC where ISCC >nul 2>&1 && set "ISCC=ISCC"

if not defined ISCC (
    echo [错误] 未找到 Inno Setup 的 ISCC.exe。
    echo 请先到 Inno Setup 官网下载安装（免费）：https://jrsoftware.org/isdl.php
    echo 安装完成后重新双击本脚本。
    echo 不想安装也可以：直接使用 dist\MC离线启动器 文件夹里的 MC离线启动器.exe（免安装绿色版）。
    echo.
    pause
    exit /b 1
)

echo [信息] 使用编译器：%ISCC%
echo [信息] 开始编译 installer.iss ...
"%ISCC%" installer.iss
if errorlevel 1 (
    echo.
    echo [错误] 安装包编译失败，请把上方信息截图反馈。
    pause
    exit /b 1
)

echo.
echo ============================================================
echo   安装包已生成在 installer_output\ 目录，文件名形如：
echo   MC离线启动器-Setup-1.0.0.exe
echo   安装时默认装到当前用户目录（无需管理员权限），
echo   config.json / instances 会生成在安装目录，卸载不删除用户数据。
echo ============================================================
echo.
pause
endlocal
