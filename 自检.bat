@echo off
chcp 936 >nul
title Qingyao - 环境自检
setlocal EnableExtensions EnableDelayedExpansion
cd /d "%~dp0"
set "MC_CHECK_NO_PAUSE=1"
echo 正在运行环境自检：只读环境、不安装依赖，缺什么会写进报告。
echo 首次运行会先创建 .venv（约 10 秒），之后自检本身通常 10-30 秒。
echo.
call "%~dp0run.bat" --check
set "CHECK_RC=!errorlevel!"
echo.
echo ============================================================
echo   自检退出码：!CHECK_RC!
echo   完整报告：%~dp0logs\自检报告.txt
echo   本版只有 Qt（PySide6）一套界面，没有别的界面可选
echo   缺 PySide6：双击「安装界面依赖.bat」装一次即可，之后双击 run.bat 直接进
echo   自检只读环境、不装任何东西，失败也不影响启动
echo ============================================================
echo.
pause
endlocal
exit /b 0
