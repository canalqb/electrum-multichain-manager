# Instala o plugin MultiChain Wallet Manager como plugin INTERNO do Electrum 4.8.x
# (não exige assinatura/senha de plugins externos).
# Uso: clique direito -> "Executar com o PowerShell" (será pedido Administrador).
$ErrorActionPreference = 'Stop'
$src = Split-Path -Parent $MyInvocation.MyCommand.Path
$dstRoot = 'C:\Program Files\Electrum\_internal\electrum\plugins'
$dst = Join-Path $dstRoot 'multichain_manager'

$isAdmin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
if (-not $isAdmin) {
    Write-Host 'Solicitando privilegios de Administrador...'
    $argsList = "-NoProfile -ExecutionPolicy Bypass -File `"$PSCommandPath`""
    Start-Process powershell.exe -Verb RunAs -ArgumentList $argsList
    exit
}

if (-not (Test-Path $dstRoot)) { throw "Pasta do Electrum nao encontrada: $dstRoot" }

# 1) confere se o Electrum esta fechado
$procs = Get-Process -Name 'electrum-4.8.2*' -ErrorAction SilentlyContinue
if ($procs) {
    Write-Host 'FECHANDO o Electrum...'
    $procs | Stop-Process -Force
    Start-Sleep -Seconds 2
}

# 2) backup se ja existir
if (Test-Path $dst) {
    $bk = "$dst.backup_" + (Get-Date -Format 'yyyyMMdd_HHmmss')
    Copy-Item -Recurse -Force $dst $bk
    Write-Host "Backup criado: $bk"
    Remove-Item -Recurse -Force $dst
}

# 3) copia a pasta do plugin (sem __pycache__)
New-Item -ItemType Directory -Path $dst | Out-Null
Copy-Item -Recurse -Force (Join-Path $src '*') $dst
Get-ChildItem -Path $dst -Recurse -Directory -Filter '__pycache__' | Remove-Item -Recurse -Force
Remove-Item -Recurse -Force (Join-Path $dst 'tests') -ErrorAction SilentlyContinue
Remove-Item -Recurse -Force (Join-Path $dst 'dist') -ErrorAction SilentlyContinue
Write-Host "Plugin copiado para: $dst"

# 4) habilita o plugin no config do Electrum (preserva o restante do JSON)
$cfgPath = Join-Path $env:APPDATA 'Electrum\config'
if (Test-Path $cfgPath) {
    try {
        $cfg = Get-Content -Raw -Encoding UTF8 $cfgPath | ConvertFrom-Json
        if (-not $cfg.plugins) {
            $cfg | Add-Member -NotePropertyName plugins -NotePropertyValue ([pscustomobject]@{})
        }
        $cfg.plugins | Add-Member -NotePropertyName 'multichain_manager' -NotePropertyValue ([pscustomobject]@{ enabled = $true }) -Force
        $cfg | ConvertTo-Json -Depth 10 | Set-Content -Encoding UTF8 $cfgPath
        Write-Host 'Config atualizado: plugins.multichain_manager.enabled = true'
    } catch {
        Write-Host "AVISO: nao foi possivel editar o config automaticamente: $_"
        Write-Host 'Abra o Electrum e habilite MultiChain Wallet Manager em Configuracoes > Configurar plugins.'
    }
} else {
    Write-Host "Config nao encontrado ($cfgPath). Habilite o plugin pelas Configuracoes do Electrum."
}

Write-Host ''
Write-Host 'Pronto. Abra o Electrum; o plugin aparece no menu Carteira > MultiChain Manager.'
Read-Host 'Pressione ENTER para sair'
