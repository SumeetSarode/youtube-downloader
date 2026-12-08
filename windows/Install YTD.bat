@echo off
rem Double-click to install YTD and put a "YTD" icon on the Desktop. Safe to run again.
rem Everything is one block on purpose: cmd re-reads a .bat while it runs, so nothing may follow it.
title Install YTD
if exist "%~dp0ytd.ps1" (
    powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0ytd.ps1" -Install & exit /b
) else (
    powershell -NoProfile -ExecutionPolicy Bypass -Command "$ErrorActionPreference='Stop'; [Net.ServicePointManager]::SecurityProtocol='Tls12'; $ProgressPreference='SilentlyContinue'; $u=$env:YTD_SETUP_URL; if(-not $u){$u='https://github.com/SumeetSarode/youtube-downloader/archive/refs/heads/release.zip'}; $z=Join-Path $env:TEMP 'ytd-setup.zip'; $d=Join-Path $env:TEMP 'ytd-setup'; Invoke-WebRequest $u -OutFile $z -UseBasicParsing; if(Test-Path $d){Remove-Item $d -Recurse -Force}; Expand-Archive $z $d; & (Get-ChildItem $d -Recurse -Filter ytd.ps1 | Select-Object -First 1).FullName -Install" & exit /b
)
