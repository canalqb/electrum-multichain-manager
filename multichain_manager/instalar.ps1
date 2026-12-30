# =============================================================================
# Instalador automatico — MultiChain Wallet Manager (Electrum 4.8.2 / Windows)
#
# Baixa o ZIP mais recente do GitHub, instala em
#   C:\Program Files\Electrum\_internal\electrum\plugins\multichain_manager
# habilita o plugin no config do Electrum e abre o Electrum.
#
# Uso (PowerShell normal — o script pede Administrador sozinho):
#   irm https://raw.githubusercontent.com/canalqb/electrum-multichain-manager/main/instalar.ps1 | iex
# ou clique direito em instalar.bat -> Executar
# =============================================================================
$ErrorActionPreference = 'Stop'
$RepoRaw    = 'https://raw.githubusercontent.com/canalqb/electrum-multichain-manager/main'
$ZipUrl     = "$RepoRaw/multichain_manager/dist/multichain_manager-1.1.2.zip"
$PluginName = 'multichain_manager'
$FixTrx     = $true   # true = aplica tambem a correcao do tronwif (backup antes)

function Test-Admin {
    ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
}

# --- 1) elevacao automatica ------------------------------------------------
if (-not (Test-Admin)) {
    Write-Host 'Solicitando privilegios de Administrador...' -ForegroundColor Yellow
    if ($PSCommandPath -and (Test-Path $PSCommandPath)) {
        $cmd = "& '" + $PSCommandPath + "'"
    } else {
        $cmd = "irm '" + $RepoRaw + "/instalar.ps1' | iex"
    }
    $elevou = $false
    try {
        Start-Process powershell.exe -Verb RunAs -ArgumentList @('-NoProfile', '-ExecutionPolicy', 'Bypass', '-Command', $cmd) -ErrorAction Stop | Out-Null
        $elevou = $true
    } catch {
        $elevou = $false
    }
    if (-not $elevou) {
        Write-Host ''
        Write-Host 'NAO FOI POSSIVEL PEDIR ADMINISTRADOR AUTOMATICAMENTE (Acesso negado / UAC bloqueado).' -ForegroundColor Red
        Write-Host 'Abra o PowerShell como Administrador: botao Iniciar -> clique direito -> "Terminal (Administrador)"' -ForegroundColor Yellow
        Write-Host ' (ou "Windows PowerShell (Administrador)") e rode o mesmo comando de novo:' -ForegroundColor Yellow
        Write-Host ('  irm ' + $RepoRaw + '/instalar.ps1 | iex') -ForegroundColor Cyan
        Write-Host ''
        Write-Host 'Alternativa sem script (manual), no PowerShell Administrador:' -ForegroundColor Yellow
        Write-Host '  $z = "$env:TEMP\mcm.zip"; Invoke-WebRequest "' + $ZipUrl + '" -OutFile $z -UseBasicParsing' -ForegroundColor Cyan
        Write-Host '  $t = "$env:TEMP\mcm_x"; Remove-Item -Recurse -Force $t -ErrorAction SilentlyContinue; Expand-Archive $z $t -Force' -ForegroundColor Cyan
        Write-Host '  $d = "C:\Program Files\Electrum\_internal\electrum\plugins\multichain_manager"' -ForegroundColor Cyan
        Write-Host '  Get-Process -Name "electrum-4*" -ErrorAction SilentlyContinue | Stop-Process -Force' -ForegroundColor Cyan
        Write-Host '  if (Test-Path $d) { Move-Item $d "$d.backup_$(Get-Date -Format yyyyMMdd_HHmmss)" -Force }' -ForegroundColor Cyan
        Write-Host '  Copy-Item -Recurse -Force "$t\multichain_manager" $d' -ForegroundColor Cyan
        Write-Host '  Start-Process "C:\Program Files\Electrum\electrum-4.8.2.exe"' -ForegroundColor Cyan
        exit 1
    }
    exit
}

# --- 2) localizar a pasta do Electrum -------------------------------------
$candidates = @(
    'C:\Program Files\Electrum\_internal\electrum\plugins',
    'C:\Program Files (x86)\Electrum\_internal\electrum\plugins'
)
$dstRoot = $null
foreach ($c in $candidates) { if (Test-Path $c) { $dstRoot = $c; break } }
if (-not $dstRoot) {
    $exe = Get-ChildItem -Path 'C:\Program Files' -Filter 'electrum-4*.exe' -Recurse -ErrorAction SilentlyContinue |
           Select-Object -First 1
    if ($exe -and (Test-Path (Join-Path $exe.DirectoryName '_internal\electrum\plugins'))) {
        $dstRoot = Join-Path $exe.DirectoryName '_internal\electrum\plugins'
    }
}
if (-not $dstRoot) {
    throw 'Pasta de plugins do Electrum 4.8.x nao encontrada. Instale o Electrum de electrum.org e rode de novo.'
}
$dst = Join-Path $dstRoot $PluginName
$electrumRoot = $dstRoot -replace '\\_internal\\electrum\\plugins$', ''
Write-Host ("Electrum encontrado em: " + $electrumRoot)

# --- 3) fechar o Electrum --------------------------------------------------
$procs = Get-Process -Name 'electrum-4*' -ErrorAction SilentlyContinue
if ($procs) {
    Write-Host 'Fechando o Electrum...'
    $procs | Stop-Process -Force
    Start-Sleep -Seconds 2
}

# --- 4) baixar e extrair o ZIP --------------------------------------------
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
$tmpZip = Join-Path $env:TEMP ('mcm_' + [guid]::NewGuid().ToString('N') + '.zip')
$tmpDir = Join-Path $env:TEMP ('mcm_' + [guid]::NewGuid().ToString('N'))
if ($env:MCM_ZIP -and (Test-Path $env:MCM_ZIP)) {
    Write-Host ("Usando ZIP local: " + $env:MCM_ZIP)
    $tmpZip = $env:MCM_ZIP
} else {
    Write-Host ("Baixando " + $ZipUrl + " ...")
    Invoke-WebRequest -Uri $ZipUrl -OutFile $tmpZip -UseBasicParsing
}
Expand-Archive -Path $tmpZip -DestinationPath $tmpDir -Force
$srcDir = Join-Path $tmpDir $PluginName
if (-not (Test-Path (Join-Path $srcDir 'manifest.json'))) {
    throw "ZIP invalido: manifest.json nao encontrado em $srcDir"
}

# --- 5) instalar -----------------------------------------------------------
if (Test-Path $dst) {
    $bk = $dst + '.backup_' + (Get-Date -Format 'yyyyMMdd_HHmmss')
    Move-Item -Path $dst -Destination $bk -Force
    Write-Host ("Versao anterior movida para: " + $bk)
}
New-Item -ItemType Directory -Path $dst -Force | Out-Null
Copy-Item -Path (Join-Path $srcDir '*') -Destination $dst -Recurse -Force
Get-ChildItem -Path $dst -Recurse -Directory -Filter '__pycache__' -ErrorAction SilentlyContinue |
    Remove-Item -Recurse -Force -ErrorAction SilentlyContinue
Remove-Item -Recurse -Force (Join-Path $dst 'tests') -ErrorAction SilentlyContinue

# --- 6) habilitar no config do Electrum (sem BOM!) ------------------------
$cfgPath = Join-Path $env:APPDATA 'Electrum\config'
if (Test-Path $cfgPath) {
    try {
        $cfg = Get-Content -Raw -Encoding UTF8 $cfgPath | ConvertFrom-Json
        if (-not ($cfg.PSObject.Properties.Name -contains 'plugins')) {
            $cfg | Add-Member -NotePropertyName plugins -NotePropertyValue ([pscustomobject]@{})
        }
        $names = @($cfg.plugins.PSObject.Properties.Name)
        if ($names -contains $PluginName) {
            $entry = $cfg.plugins.$PluginName
            if ($entry -is [pscustomobject]) {
                if (@($entry.PSObject.Properties.Name) -contains 'enabled') { $entry.enabled = $true }
                else { $entry | Add-Member -NotePropertyName enabled -NotePropertyValue $true -Force }
            } else {
                $cfg.plugins | Add-Member -NotePropertyName $PluginName -NotePropertyValue ([pscustomobject]@{ enabled = $true }) -Force
            }
        } else {
            $cfg.plugins | Add-Member -NotePropertyName $PluginName -NotePropertyValue ([pscustomobject]@{ enabled = $true }) -Force
        }
        $json = $cfg | ConvertTo-Json -Depth 12
        [System.IO.File]::WriteAllText($cfgPath, $json, (New-Object System.Text.UTF8Encoding($false)))
        Write-Host 'Config do Electrum: plugins.multichain_manager.enabled = true'
    } catch {
        Write-Host ("AVISO: nao consegui editar o config automaticamente: " + $_) -ForegroundColor Yellow
        Write-Host 'Abra o Electrum e habilite em Configuracoes > Configurar plugins.'
    }
} else {
    Write-Host ("AVISO: config do Electrum nao encontrado em " + $cfgPath) -ForegroundColor Yellow
}

# --- 7) correcao do tronwif (opcional, com backup) ------------------------
if ($FixTrx) {
    $trxDst = Join-Path $dstRoot 'tronwif\trx_address_list.py'
    if (Test-Path $trxDst) {
        try {
            $trxUrl = "$RepoRaw/tronwif/trx_address_list.py"
            $trxTmp = Join-Path $env:TEMP 'trx_address_list_new.py'
            Invoke-WebRequest -Uri $trxUrl -OutFile $trxTmp -UseBasicParsing
            $bak = $trxDst + '.bak_' + (Get-Date -Format 'yyyyMMdd_HHmmss')
            Copy-Item -Force $trxDst $bak
            Copy-Item -Force $trxTmp $trxDst
            Remove-Item -Force $trxTmp -ErrorAction SilentlyContinue
            Write-Host ("tronwif corrigido (backup: " + $bak + ")")
        } catch {
            Write-Host ("AVISO: nao consegui atualizar o tronwif: " + $_) -ForegroundColor Yellow
        }
    }
}

# --- 8) validar ------------------------------------------------------------
$required = @('manifest.json', '__init__.py', 'qt.py', 'core\service.py', 'chains\evm_adapter.py',
              'gui\dashboard.py', 'data\evm_indexers.json')
$missing = @($required | Where-Object { -not (Test-Path (Join-Path $dst $_)) })
if ($missing.Count -gt 0) {
    throw ('Instalacao incompleta. Faltando: ' + ($missing -join ', '))
}
$fm = Get-Content -Raw (Join-Path $dst 'manifest.json') | ConvertFrom-Json
$nfiles = (Get-ChildItem $dst -Recurse -File | Measure-Object).Count
Write-Host ''
Write-Host ('OK! Plugin instalado em: ' + $dst) -ForegroundColor Green
Write-Host ('  name=' + $fm.name + ' | fullname=' + $fm.fullname + ' | version=' + $fm.version + ' | arquivos=' + $nfiles)

Remove-Item -Force $tmpZip -ErrorAction SilentlyContinue
Remove-Item -Recurse -Force $tmpDir -ErrorAction SilentlyContinue

# --- 9) abrir o Electrum ---------------------------------------------------
$exePath = Get-ChildItem -Path $electrumRoot -Filter 'electrum-4*.exe' -ErrorAction SilentlyContinue |
           Where-Object { $_.Name -notmatch 'debug' } | Select-Object -First 1
if ($exePath) {
    Write-Host 'Abrindo o Electrum...'
    Start-Process $exePath.FullName
} else {
    Write-Host 'Abra o Electrum manualmente. O plugin aparece no menu Carteira > MultiChain Manager.'
}
Write-Host ''
Write-Host 'Diagnostico: se o menu nao aparecer, veja %USERPROFILE%\.multichain_manager\plugin.log'
if (-not $PSCommandPath) { Start-Sleep -Seconds 4 }
