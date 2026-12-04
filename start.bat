@echo off
setlocal
cd /d "%~dp0"
set "UV_CACHE_DIR=%~dp0.uv-cache"
if exist "E:\DevTools\Build\uv\bin\uv.exe" (
  set "UV_EXE=E:\DevTools\Build\uv\bin\uv.exe"
) else (
  set "UV_EXE=uv"
)
"%UV_EXE%" run python -m infosort serve
echo.
echo InfoSort server stopped. Press any key to close.
pause >nul