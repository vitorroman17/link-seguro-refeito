#requires -Version 7
param(
  [Parameter(Mandatory = $false)]
  [string]$Root = 'C:\link-seguro-refeito',
  # backend dev, frontend, backend via docker, vite dev
  [int[]]$PortsToProbe = @(8000, 99, 8980, 5173)
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

# ========== Helpers ==========
function New-Result {
  param(
    [string]$Category, [string]$Check, [bool]$Ok,
    [string]$Details = '', [string]$FixHint = ''
  )
  [pscustomobject]@{
    Category = $Category; Check = $Check; OK = $Ok
    Details  = $Details;  FixHint = $FixHint
  }
}

function Is-Admin {
  $id = [Security.Principal.WindowsIdentity]::GetCurrent()
  $p  = [Security.Principal.WindowsPrincipal]::new($id)
  $p.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
}

function Test-Command { param([string]$Name) [bool](Get-Command $Name -ErrorAction SilentlyContinue) }

function Run-Cmd {
  param([string]$Exe, [string[]]$Args = @(), [int]$TimeoutSec = 8)
  try {
    $p = [System.Diagnostics.Process]::new()
    $p.StartInfo = [System.Diagnostics.ProcessStartInfo]::new()
    $p.StartInfo.FileName = $Exe
    foreach($a in $Args){ [void]$p.StartInfo.ArgumentList.Add($a) }
    $p.StartInfo.RedirectStandardOutput = $true
    $p.StartInfo.RedirectStandardError  = $true
    $p.StartInfo.UseShellExecute = $false
    [void]$p.Start()
    if (-not $p.WaitForExit($TimeoutSec*1000)) { $p.Kill(); return $null }
    $out = $p.StandardOutput.ReadToEnd() + $p.StandardError.ReadToEnd()
    if ([string]::IsNullOrWhiteSpace($out)) { "ExitCode=$($p.ExitCode)" } else { $out.Trim() }
  } catch { $_.Exception.Message }
}

function Test-TcpPort {
  param([int]$Port, [string]$TargetHost='127.0.0.1', [int]$TimeoutMs=700)
  try {
    $c = [System.Net.Sockets.TcpClient]::new()
    $iar = $c.BeginConnect($TargetHost, $Port, $null, $null)
    if (-not $iar.AsyncWaitHandle.WaitOne($TimeoutMs)) { $c.Close(); return $false }
    $c.EndConnect($iar); $c.Close(); $true
  } catch { $false }
}

function Try-Http { param([string]$Url,[int]$TimeoutSec=3)
  try { $r = Invoke-WebRequest -UseBasicParsing -TimeoutSec $TimeoutSec -Uri $Url; ($r.StatusCode -ge 200 -and $r.StatusCode -lt 500) }
  catch { $false }
}

function Test-FirewallAllow { param([int]$Port)
  try {
    $rules = Get-NetFirewallRule -ErrorAction Stop | Where-Object {$_.Enabled -eq 'True' -and $_.Action -eq 'Allow' -and $_.Direction -eq 'Inbound'}
    foreach($r in $rules){
      $pf = Get-NetFirewallPortFilter -AssociatedNetFirewallRule $r -ErrorAction SilentlyContinue
      if ($pf -and ($pf.LocalPort -contains "$Port" -or $pf.LocalPort -eq "$Port")) { return $true }
    }
    $false
  } catch { $false }
}

# ========== Checks ==========
$results = @()

# Ambiente
$psOk  = ($PSVersionTable.PSVersion.Major -ge 7)
$adm   = Is-Admin
$results += New-Result 'Ambiente' 'PowerShell 7+' $psOk $PSVersionTable.PSVersion.ToString() 'Abra pwsh 7+'
$results += New-Result 'Ambiente' 'Admin (recomendado)' $adm ($adm ? 'Sim' : 'Não') 'Abra como Administrador p/ firewall/serviços'

# Estrutura do projeto
$results += New-Result 'Estrutura' 'Raiz do projeto' (Test-Path $Root) $Root 'Ajuste -Root para a pasta descompactada'
$results += New-Result 'Estrutura' 'backend/' (Test-Path (Join-Path $Root 'backend')) (Join-Path $Root 'backend')
$results += New-Result 'Estrutura' 'backend/app.py OU main.py' ( (Test-Path (Join-Path $Root 'backend\app.py')) -or (Test-Path (Join-Path $Root 'backend\main.py')) ) 'Procura app.py ou main.py'
$results += New-Result 'Estrutura' 'backend/requirements.txt' (Test-Path (Join-Path $Root 'backend\requirements.txt')) 'Dependências Python'
$results += New-Result 'Estrutura' 'frontend/' (Test-Path (Join-Path $Root 'frontend')) (Join-Path $Root 'frontend')
$results += New-Result 'Estrutura' 'frontend/index.html' (Test-Path (Join-Path $Root 'frontend\index.html')) 'Página principal'
$results += New-Result 'Estrutura' 'ops/' (Test-Path (Join-Path $Root 'ops')) (Join-Path $Root 'ops')
$results += New-Result 'Estrutura' 'ops/docker-compose.yml' (Test-Path (Join-Path $Root 'ops\docker-compose.yml')) 'Compose'
$results += New-Result 'Estrutura' 'ops/cloudflared/config.yml' (Test-Path (Join-Path $Root 'ops\cloudflared\config.yml')) 'Config Cloudflared (opcional)'

# Ferramentas
$pythonExe = if (Test-Command 'python') { 'python' } elseif (Test-Command 'py') { 'py' } else { $null }
$pyFound   = [bool]$pythonExe
$pyDetails = if ($pyFound) { Run-Cmd $pythonExe @('--version') } else { 'não encontrado' }
$results  += New-Result 'Ferramentas' 'Python disponível' $pyFound $pyDetails 'Instale Python 3 e adicione ao PATH'

$hasPip  = Test-Command 'pip'
$hasPip3 = Test-Command 'pip3'
$pipOk   = $hasPip -or $hasPip3
$pipDet  = if ($hasPip) { Run-Cmd 'pip'  @('--version') } elseif ($hasPip3) { Run-Cmd 'pip3' @('--version') } else { 'não encontrado' }
$results += New-Result 'Ferramentas' 'pip disponível' $pipOk $pipDet

$nodeOk  = Test-Command 'node'
$nodeDet = $nodeOk ? (Run-Cmd 'node' @('--version')) : 'não encontrado'
$results += New-Result 'Ferramentas' 'Node.js' $nodeOk $nodeDet

$npmOk   = Test-Command 'npm'
$npmDet  = $npmOk ? (Run-Cmd 'npm' @('--version')) : 'não encontrado'
$results += New-Result 'Ferramentas' 'npm' $npmOk $npmDet

$dockerOk  = Test-Command 'docker'
$dockerDet = $dockerOk ? (Run-Cmd 'docker' @('version','--format','{{.Client.Version}}')) : 'não encontrado'
$composeDet= $dockerOk ? (Run-Cmd 'docker' @('compose','version')) : 'docker não instalado'
$results  += New-Result 'Ferramentas' 'Docker CLI' $dockerOk $dockerDet
$results  += New-Result 'Ferramentas' 'Docker Compose' $dockerOk $composeDet

$cfOk   = Test-Command 'cloudflared'
$cfDet  = $cfOk ? (Run-Cmd 'cloudflared' @('--version')) : 'não encontrado'
$results+= New-Result 'Ferramentas' 'cloudflared' $cfOk $cfDet

# Dependências Python (teste leve)
if ($pyFound -and (Test-Path (Join-Path $Root 'backend\requirements.txt'))) {
  $cmd = if ($pythonExe -eq 'py') { @('-3','-c','import fastapi,uvicorn; print("ok")') } else { @('-c','import fastapi,uvicorn; print("ok")') }
  $out = Run-Cmd $pythonExe $cmd
  $ok  = ($out -match 'ok')
  $results += New-Result 'Python/Backend' 'Import fastapi/uvicorn' $ok $out 'Crie .venv e instale requirements.txt'
} else {
  $results += New-Result 'Python/Backend' 'Import fastapi/uvicorn' $false 'Python/requirements ausente' 'Verifique Python e requirements.txt'
}

# Portas
foreach($p in $PortsToProbe){
  $isOpen = Test-TcpPort -Port $p
  $det = $isOpen ? 'conexão estabelecida' : 'sem resposta'
  $results += New-Result 'Portas' ("Porta TCP {0} aberta" -f $p) $isOpen $det
}

# HTTP locais
$ok8000 = (Try-Http 'http://127.0.0.1:8000/docs') -or (Try-Http 'http://127.0.0.1:8000/healthz')
$results += New-Result 'HTTP' 'http://localhost:8000/docs ou /healthz' $ok8000 'Backend dev (uvicorn)'
$results += New-Result 'HTTP' 'http://localhost:8980/docs (docker)' (Try-Http 'http://127.0.0.1:8980/docs') 'Backend via Docker'
$results += New-Result 'HTTP' 'http://localhost:99'  (Try-Http 'http://127.0.0.1:99')   'Frontend'
$results += New-Result 'HTTP' 'http://localhost:5173' (Try-Http 'http://127.0.0.1:5173') 'Dev server (Vite)'

# Firewall
foreach($p in @(8000,99,8980)){
  $fw  = Test-FirewallAllow -Port $p
  $det = $fw ? 'Regra encontrada' : 'Não confirmado'
  $results += New-Result 'Firewall' ("Inbound liberado {0}" -f $p) $fw $det 'Abra a porta se for expor localmente'
}

# Relatórios
$reportDir = Join-Path $Root 'reports'
if (-not (Test-Path $reportDir)) { New-Item -ItemType Directory -Path $reportDir | Out-Null }
$ts = (Get-Date).ToString('yyyyMMdd-HHmmss')
$jsonPath = Join-Path $reportDir ("hostcheck-{0}.json" -f $ts)
$csvPath  = Join-Path $reportDir ("hostcheck-{0}.csv"  -f $ts)

$results | ConvertTo-Json -Depth 4 | Out-File -Encoding UTF8 $jsonPath
$results | Export-Csv -NoTypeInformation -Encoding UTF8 $csvPath

$results | Sort-Object Category, Check | Format-Table -AutoSize
Write-Host "`nRelatórios:`n  JSON: $jsonPath`n  CSV : $csvPath" -ForegroundColor Cyan
