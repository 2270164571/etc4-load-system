@echo off
chcp 65001 >nul
title CET Exam Workbench (Ctrl+R: Restart)
powershell.exe -NoLogo -NoProfile -ExecutionPolicy Bypass -File "%~dp0启动试卷工作台.ps1" %*
set "workbench_exit=%errorlevel%"
if not "%workbench_exit%"=="0" (
  echo.
  echo Startup failed. See workbench_data\runtime\logs\workbench-startup.log.
  pause
)
exit /b %workbench_exit%
