@echo off
setlocal
pushd "%~dp0" || exit /b 1
chcp 65001 >nul
"python\python.exe" -I -X utf8 -Bu "bench\runner.py" %*
popd
pause
