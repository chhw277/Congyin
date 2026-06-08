@echo off
echo Building BiliMusicPlugin...
dotnet build -c Release
if %ERRORLEVEL% == 0 (
    echo.
    echo Build succeeded! Output: ..\BiliMusicPlugin.dll
) else (
    echo.
    echo Build failed!
)
pause
