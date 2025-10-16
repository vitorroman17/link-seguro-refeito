# START ALL — backend, docker (se houver) e cloudflared; garante algo na porta 99 (frontend)
$ErrorActionPreference = "SilentlyContinue"
$root   = Split-Path -Parent $PSScriptRoot
$logDir = Join-Path $root "reports\logs"
$pidDir = Join-Path $root "reports\pids"
New-Item -ItemType Directory -Force -Path $logDir,$pidDir | Out-Null
$ts = Get-Date -Format "yyyyMMdd-HHmmss"

# venv + deps
$venv = Join-Path $root ".venv"
$py   = Join-Path $venv "Scripts\python.exe"
if(-not (Test-Path $py)){
  if(Get-Command py -ErrorAction SilentlyContinue){ & py -3 -m venv $venv } else { & python -m venv $venv }
  & $py -m ensurepip --upgrade
  & $py -m pip install -U pip setuptools wheel
}
if(Test-Path "$root\backend\requirements.txt"){ & $py -m pip install -r "$root\backend\requirements.txt" }

# backend (uvicorn oculto)
$uvOut = Join-Path $logDir "uvicorn-$ts.out.log"
$uvErr = Join-Path $logDir "uvicorn-$ts.err.log"
$uvArgs=@('-m','uvicorn','backend.app:app','--host','127.0.0.1','--port','8000','--log-level','info')
$uv = Start-Process -FilePath $py -ArgumentList $uvArgs -WindowStyle Hidden -PassThru `
     -RedirectStandardOutput $uvOut -RedirectStandardError $uvErr
$uv.Id | Set-Content (Join-Path $pidDir "uvicorn.pid")

# docker compose (se houver)
$dcFile = Join-Path $PSScriptRoot "docker-compose.yml"
if(Test-Path $dcFile){ Push-Location $PSScriptRoot; docker compose up -d | Out-Null; Pop-Location }

# garantir algo na porta 99 (docker OU fallback http.server)
Start-Sleep 3
$port99 = $false
try{ $port99 = (Get-NetTCPConnection -State Listen -LocalPort 99 -ErrorAction Stop) -ne $null }catch{}
if(-not $port99){
  $frontDir = Join-Path $root "frontend"
  if(Test-Path $frontDir){
    $frontOut = Join-Path $logDir "frontend-$ts.out.log"
    $frontErr = Join-Path $logDir "frontend-$ts.err.log"
    $httpArgs=@('-m','http.server','99','-d',$frontDir)
    $fp = Start-Process -FilePath $py -ArgumentList $httpArgs -WindowStyle Hidden -PassThru `
          -RedirectStandardOutput $frontOut -RedirectStandardError $frontErr
    $fp.Id | Set-Content (Join-Path $pidDir "frontend_http.pid")
  }
}

# cloudflared
function Get-CfExe { try{ (Get-Command cloudflared -ErrorAction Stop).Source }catch{ $p='C:\Program Files\Cloudflare\cloudflared\cloudflared.exe'; if(Test-Path $p){$p}else{'cloudflared'} } }
$cf=Get-CfExe
$cfg=Join-Path $env:USERPROFILE ".cloudflared\config.yml"
$uuid=$null
if(Test-Path $cfg){ $m=Select-String -Path $cfg -Pattern '^\s*tunnel\s*:\s*([0-9a-f-]+)' | Select-Object -First 1; if($m){ $uuid=$m.Matches[0].Groups[1].Value } }
$cfOut=Join-Path $logDir "cloudflared-$ts.out.log"
$cfErr=Join-Path $logDir "cloudflared-$ts.err.log"
$cfArgs=@('tunnel','--config',$cfg,'run'); if($uuid){ $cfArgs += $uuid }
$cfp=Start-Process -FilePath $cf -ArgumentList $cfArgs -WindowStyle Hidden -PassThru `
     -RedirectStandardOutput $cfOut -RedirectStandardError $cfErr
$cfp.Id | Set-Content (Join-Path $pidDir "cloudflared.pid")
