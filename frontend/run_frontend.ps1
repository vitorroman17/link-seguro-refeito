$ErrorActionPreference = "Stop"
Push-Location $PSScriptRoot

Write-Host "Frontend em http://localhost:8880"
python -m http.server 8880

Pop-Location
