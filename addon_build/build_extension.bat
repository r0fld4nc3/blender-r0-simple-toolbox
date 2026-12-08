@echo off
REM %~dp0 = folder this .bat lives in (addon_build\)
SET "SCRIPT_DIR=%~dp0"
SET "PROJECT_DIR=%SCRIPT_DIR%.."

SET "BLENDER_DIR=C:\Program Files\Blender Foundation\Blender 5.2\blender.exe"
SET "SOURCE_DIR=%PROJECT_DIR%\src\r0tools_simple_toolbox"
SET "REPO_DIR=%PROJECT_DIR%\..\blender-addons-repo\release"

if not exist "%REPO_DIR%\" (
    echo Repo directory not found: "%REPO_DIR%"
    pause
    exit /b 1
)

rem Build the extension
"%BLENDER_DIR%" -b --factory-startup --command extension build --source-dir "%SOURCE_DIR%" --output-dir "%REPO_DIR%"
if errorlevel 1 (
    echo Build failed.
    pause
    exit /b 1
)

echo.
echo Press any key to continue generating server files. This is a chance to rename the file(s) if needed.
pause

rem Generate server files
"%BLENDER_DIR%" -b --factory-startup --command extension server-generate --repo-dir "%REPO_DIR%"
pause