@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"

echo [1/4] 安装依赖...
python -m pip install -r requirements.txt
if errorlevel 1 goto :error

echo [2/4] 清理旧构建...
if exist build rmdir /s /q build
if exist dist rmdir /s /q dist

echo [3/4] 打包 exe...
python -m PyInstaller --noconfirm --clean GradeLab.spec
if errorlevel 1 goto :error

echo [4/4] 生成安装包...
set "ISCC=%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe"
if not exist "%ISCC%" set "ISCC=%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe"
if not exist "%ISCC%" (
    echo 未找到 Inno Setup，跳过安装包。可执行：winget install JRSoftware.InnoSetup
    goto :done
)
"%ISCC%" installer.iss
if errorlevel 1 goto :error

:done
echo.
echo 打包完成：dist\GradeLab\GradeLab.exe
echo 安装包：dist\GradeLab-Setup-1.0.1Beta.exe
pause
exit /b 0

:error
echo.
echo 构建失败，请检查上方错误信息。
pause
exit /b 1
