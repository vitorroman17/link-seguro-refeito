@echo off
setlocal
powershell -WindowStyle Hidden -NoProfile -ExecutionPolicy Bypass -File "%~dp0ops\start_all.ps1"
