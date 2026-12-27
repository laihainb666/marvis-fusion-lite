@echo off
chcp 65001 >nul
cd /d "%~dp0"
if "%PORT%"=="" set PORT=18800
echo ==================================================
echo  AI 融合网关（纯 Python 单进程）正在启动
echo  浏览器打开: http://127.0.0.1:%PORT%/
echo ==================================================
start "" "http://127.0.0.1:%PORT%/"
python server.py
pause
