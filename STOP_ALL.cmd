@echo off
setlocal
REM Executa STOP elevado e oculto (pede UAC); espera terminar
powershell -WindowStyle Hidden -NoProfile -Command "Start-Process PowerShell -Verb RunAs -WindowStyle Hidden -Wait -ArgumentList '-NoProfile -ExecutionPolicy Bypass -File ""%~dp0ops\stop_all.ps1""'"
