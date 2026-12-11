@echo off
setlocal EnableExtensions DisableDelayedExpansion
pushd "%~dp0" || exit /b 1
set "UV_CACHE_DIR=%CD%\.work\uv-cache"
set "PYTHONUTF8=1"
set "PDF_TRANSLATER_UV=uv"
if exist ".tools\uv\bin\uv.exe" set "PDF_TRANSLATER_UV=%CD%\.tools\uv\bin\uv.exe"
"%PDF_TRANSLATER_UV%" run --locked pdf-translater %*
set "PDF_TRANSLATER_EXIT=%ERRORLEVEL%"
popd
exit /b %PDF_TRANSLATER_EXIT%
