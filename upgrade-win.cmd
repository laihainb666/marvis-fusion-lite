@echo off
chcp 65001 >nul
setlocal
set "TARGET=%~dp0"
if "%~1"=="" (
  echo 用法：把新版 zip 或解压后的目录拖到 upgrade-win.cmd 上，或执行： upgrade-win.cmd 新包路径
  echo 例：  upgrade-win.cmd "%%USERPROFILE%%\Downloads\Marvis-Fusion-Python网关-v2.7.5.zip"
  pause
  exit /b 1
)
where python >nul 2>nul
if errorlevel 1 (
  echo 未找到 python，请先安装 Python 3.9+ 并加入 PATH
  pause
  exit /b 1
)
python "%~dp0upgrade.py" --from "%~1" --to "%TARGET%"
echo.
pause
