# STOP ALL — mata docker/uvicorn/http.server/cloudflared e portas usadas
$ErrorActionPreference="SilentlyContinue"
$root   = Split-Path -Parent $PSScriptRoot
$pidDir = Join-Path $root "reports\pids"

function Kill-Port([int]$Port){
  $pids=@()
  try{ $pids = Get-NetTCPConnection -State Listen -LocalPort $Port -ErrorAction Stop | Select -ExpandProperty OwningProcess -Unique }catch{
    $lines = netstat -ano -p tcp | Select-String "LISTENING" | Select-String "[:\.]$Port\s"
    foreach($l in $lines){ $tok = ($l.ToString() -split '\s+')[-1]; if($tok -match '^\d+$'){ $pids += [int]$tok } }
    $pids = $pids | Select-Object -Unique
  }
  foreach($pid in $pids){ cmd /c "taskkill /PID $pid /F /T" | Out-Null }
}

# docker down
foreach($dc in @("$root\ops\docker-compose.yml","$root\docker-compose.yml")){
  if(Test-Path $dc){ Push-Location (Split-Path $dc); docker compose down | Out-Null; Pop-Location }
}

# cloudflared
foreach($svc in "cloudflared","Cloudflare Tunnel","CloudflareTunnelService"){ try{ sc.exe stop "$svc" 1>$null 2>$null }catch{} }
cmd /c "taskkill /IM cloudflared.exe /F /T" | Out-Null

# uvicorn
Get-CimInstance Win32_Process -Filter "Name='python.exe' OR Name='pythonw.exe'" |
  Where-Object { $_.CommandLine -match 'uvicorn\s+backend\.app:app' } |
  ForEach-Object { cmd /c "taskkill /PID $($_.ProcessId) /F /T" | Out-Null }

# http.server (frontend 99)
Get-CimInstance Win32_Process -Filter "Name='python.exe' OR Name='pythonw.exe'" |
  Where-Object { $_.CommandLine -match 'python(\.exe)?\s+-m\s+http\.server\s+99' } |
  ForEach-Object { cmd /c "taskkill /PID $($_.ProcessId) /F /T" | Out-Null }

# portas
foreach($p in 8000,99,5500,20242){ Kill-Port $p }

# limpa PIDs
Remove-Item "$pidDir\*.pid" -Force -ErrorAction SilentlyContinue
