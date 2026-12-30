@echo off
rem Instalador automatico do MultiChain Wallet Manager (Electrum 4.8.2 / Windows)
rem Clique duas vezes neste arquivo. Ele pede Administrador sozinho.
setlocal
set "PS=%~dp0instalar.ps1"
if exist "%PS%" (
  powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%PS%"
) else (
  powershell.exe -NoProfile -ExecutionPolicy Bypass -Command "irm 'https://raw.githubusercontent.com/canalqb/electrum-multichain-manager/main/instalar.ps1' | iex"
)
endlocal
