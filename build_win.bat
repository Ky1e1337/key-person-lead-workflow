@echo off
REM ============================================================
REM  打包 Windows 版（在 Windows 上运行，PyInstaller 不支持交叉编译）
REM     build_win.bat
REM  产物：dist\KeyPersonLeadWorkflow\KeyPersonLeadWorkflow.exe
REM        dist\KeyPersonLeadWorkflow-Windows-x64.zip
REM ============================================================
cd /d "%~dp0"
set PY=python

echo ==^> 安装依赖
%PY% -m pip install -r requirements.txt pyinstaller
if errorlevel 1 goto :fail

echo ==^> PyInstaller 打包
%PY% -m PyInstaller app.spec --noconfirm --clean
if errorlevel 1 goto :fail

echo ==^> 打 zip
powershell -NoProfile -Command "Compress-Archive -Path 'dist\KeyPersonLeadWorkflow\*' -DestinationPath 'dist\KeyPersonLeadWorkflow-Windows-x64.zip' -Force"
if errorlevel 1 goto :fail

echo 完成：dist\KeyPersonLeadWorkflow\KeyPersonLeadWorkflow.exe
echo 压缩包：dist\KeyPersonLeadWorkflow-Windows-x64.zip
goto :eof

:fail
echo 打包失败
exit /b 1
