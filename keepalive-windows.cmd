@echo off
rem v2.7 Marvis Fusion 无敌续航：Windows 看门狗（崩溃/僵死自动重启；关窗口不退出）
chcp 65001 >nul
cd /d "%~dp0"
set PYTHONUNBUFFERED=1
if "%PORT%"=="" set PORT=18800
where python >nul 2>nul
if errorlevel 1 (
  echo 未找到 python，请先安装 Python 3.9+ 并加入 PATH
  pause
  exit /b 1
)
:loop
python tools\watchdog.py --port %PORT% --interval 5
timeout /t 3 /nobreak >nul
goto loop
