# Aplica a correcao do travamento de "Importar da carteira" do plugin tronwif.
# Copia trx_fix\trx_address_list.py para a pasta do plugin oficial (exige Administrador).
$ErrorActionPreference = 'Stop'
$src = Join-Path (Split-Path -Parent $MyInvocation.MyCommand.Path) 'trx_fix\trx_address_list.py'
$dst = 'C:\Program Files\Electrum\_internal\electrum\plugins\tronwif\trx_address_list.py'

$isAdmin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
if (-not $isAdmin) {
    Write-Host 'Solicitando privilegios de Administrador...'
    $argsList = "-NoProfile -ExecutionPolicy Bypass -File `"$PSCommandPath`""
    Start-Process powershell.exe -Verb RunAs -ArgumentList $argsList
    exit
}
if (-not (Test-Path $src)) { throw "Arquivo corrigido nao encontrado: $src" }
if (-not (Test-Path $dst)) { throw "Plugin tronwif nao encontrado: $dst" }

$procs = Get-Process -Name 'electrum-4.8.2*' -ErrorAction SilentlyContinue
if ($procs) { $procs | Stop-Process -Force; Start-Sleep -Seconds 2 }

$bak = Join-Path $env:USERPROFILE ('Desktop\trx_address_list.py.bak_' + (Get-Date -Format 'yyyyMMdd_HHmmss'))
Copy-Item -Force $dst $bak
Write-Host "Backup do original: $bak"

Copy-Item -Force $src $dst
Write-Host "Corrigido: $dst"

try {
    & python -m py_compile $dst
    if ($LASTEXITCODE -eq 0) { Write-Host 'Sintaxe validada (py_compile OK).' }
    else { Write-Host 'AVISO: py_compile retornou erro (verifique o Python instalado).' }
} catch {
    Write-Host 'AVISO: python nao encontrado no PATH; sintaxe nao validada.'
}
Write-Host 'Reinicie o Electrum e teste o botao Importar da carteira.'
Read-Host 'Pressione ENTER para sair'
