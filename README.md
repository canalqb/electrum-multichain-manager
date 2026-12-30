# Electrum MultiChain Manager — plugins para Electrum 4.8.2

Este repositório reúne dois plugins para o **Electrum 4.8.2 (Windows)**:

| Pasta | Plugin | O que faz |
|---|---|---|
| `tronwif/` | **TronWif — TRX toolbox** | Deriva endereços TRX das chaves Bitcoin, consulta saldos TRX/TRC-20, histórico, e exporta chaves BTC (WIF comprimido/não comprimido + hex) dos endereços com movimentação. **Inclui a correção do travamento do botão "Importar da carteira"** (thread Qt segura). |
| `multichain_manager/` | **MultiChain Wallet Manager** | Registra WIF/hex, converte WIF → hex, deriva BTC (5 tipos de script), EVM (todas as redes do Chainlist) e TRX; carrega 100% das chaves e só então verifica transações em múltiplas fontes; só permite exclusão quando **todas** as consultas estão 100% sem tx. |

> ⚠️ **Nunca** publique/baixe arquivos de carteira (`default_wallet`, `*.wallet`), CSVs exportados
> nem bancos `*.db`: eles contêm chaves privadas. Este repositório contém **apenas código**.

---

## 1. TronWif — TRX toolbox (`tronwif/`)

### Instalação
1. Feche o Electrum (inclusive o ícone da bandeja).
2. PowerShell **como Administrador**:
   ```powershell
   Copy-Item -Recurse -Force .\tronwif\ "C:\Program Files\Electrum\_internal\electrum\plugins\tronwif\"
   ```
3. Abra o Electrum → menu **Carteira → TRX toolbox** → abas **Endereços TRX** e **Histórico TRX**.

### Correção do travamento na importação
O botão **"Importar da carteira"** da aba *Endereços TRX* travava a interface por três defeitos
em `TrxAddressList.import_from_wallet_dialog` (ver `RESOLVER_TRAVAMENTO_IMPORTACAO_TRX.txt`):
1. `do_import()` rodava em `TaskThread` e chamava `progress.wasCanceled()`, `progress.setValue()`
   e `QApplication.processEvents()` — widgets Qt fora da thread principal (deadlock).
2. `TaskThread.add(do_import, on_done, lambda: progress.cancel())` passava o cancelamento na
   posição de `on_error`; erros eram engolidos.
3. `self._thread = TaskThread(self)` sobrescrevia a thread de consulta de saldos.

A versão deste repositório já está corrigida: `do_import()` só emite o sinal
`import_progress`, cancelamento por `threading.Event`, `TaskThread.add(task, on_success,
on_done, on_error, cancel=...)` e thread própria `self._import_thread`.
Se o plugin instalado ainda for a versão antiga, use `multichain_manager/aplicar_correcao_trx.ps1`
ou copie `tronwif/` por cima da pasta instalada.

---

## 2. MultiChain Wallet Manager (`multichain_manager/`)

### O que faz
1. **Entrada**: cola um ou mais WIF (comprimido ou não), hex (com/sem `0x`) ou decimal — ou
   importa CSV, ou exporta da carteira Electrum aberta.
2. **Automaticamente**: converte cada WIF em **hexadecimal (64)**, deriva os 5 endereços BTC
   (`p2pkh`, `p2pkh_u`, `p2wpkh`, `p2wpkh-p2sh`, `p2tr`) + scripthashes, o endereço EVM (`0x...`,
   igual em todas as redes) e o endereço TRON (`T...`).
3. **Carrega 100%** das chaves antes de qualquer consulta (pendente/erro bloqueia a verificação).
4. **Verifica transações** em BTC (consenso de 6 servidores Electrum + 2 Esplora + confirmação
   opcional blockchain.info), TRON (Tronscan + TronGrid) e todas as redes EVM do Chainlist
   (RPC público + Blockscout/Routescan/Etherscan V2).
5. **Classifica**: `Com transações` (preservar) · `Sem transações` (elegível) · `Inconclusiva`
   (preservar). Só é "Sem transações" quando **todas** as redes/tipos consultados responderam zero;
   qualquer erro, timeout, rede sem indexador ou consulta pendente => **inconclusivo => não exclui**.
6. **Exclusão segura**: simulação → confirmação dupla → backup JSON (`~/.multichain_manager/backups/`)
   → revalidação. Remove apenas do banco do plugin (`~/.multichain_manager/registry.db`), nunca
   altera a carteira Electrum.
7. **Auditoria**: tabela `audit` + relatório em texto/JSON.

### Instalação automática (um comando — recomendado)
Feche o Electrum e cole no PowerShell (normal; o instalador pede Administrador sozinho):
```powershell
irm https://raw.githubusercontent.com/canalqb/electrum-multichain-manager/main/instalar.ps1 | iex
```
Ele baixa o ZIP do repositório, copia para
`C:\Program Files\Electrum\_internal\electrum\plugins\multichain_manager`, aplica a
correção do `tronwif` (com backup), habilita o plugin no config (sem BOM) e abre o Electrum.
Também há `instalar.bat` (na raiz do repositório) para executar localmente.

### Se o Windows Defender ou o UAC atrapalhar
O script `instalar.ps1` não é assinado digitalmente e baixa/copia arquivos para
`Program Files`, então o Windows Defender (SmartScreen / Acesso controlado a pastas) pode
marcá-lo como ameaça, e o `Start-Process -Verb RunAs` pode falhar com **"Acesso negado"**
quando o PowerShell atual não pode pedir elevação (por exemplo, política de UAC ou Defender).

O que fazer:
1. **Abra o PowerShell como Administrador** (botão Iniciar → clique direito → *Terminal (Administrador)*)
   e rode o mesmo comando. Sem o pedido de elevação, não há o erro de `Start-Process`.
2. Se o Defender bloquear o download, verifique o histórico em
   *Segurança do Windows → Proteção contra vírus e ameaças → Histórico de proteção* e escolha
   **Permitir no dispositivo** (o arquivo é o instalador do seu próprio repositório).
   Só adicione exclusão para a pasta `C:\Program Files\Electrum\_internal\electrum\plugins\multichain_manager`
   ou para o `instalar.ps1` se você confiar no código — confira o SHA-256 do ZIP publicado:
   `Get-FileHash .\multichain_manager-1.1.2.zip -Algorithm SHA256`.
3. **Instalação manual (sem script)** — no PowerShell Administrador:
```powershell
$z = "$env:TEMP\mcm.zip"
Invoke-WebRequest "https://raw.githubusercontent.com/canalqb/electrum-multichain-manager/main/multichain_manager/dist/multichain_manager-1.1.2.zip" -OutFile $z -UseBasicParsing
$t = "$env:TEMP\mcm_x"; Remove-Item -Recurse -Force $t -ErrorAction SilentlyContinue; Expand-Archive $z $t -Force
$d = "C:\Program Files\Electrum\_internal\electrum\plugins\multichain_manager"
Get-Process -Name "electrum-4*" -ErrorAction SilentlyContinue | Stop-Process -Force
if (Test-Path $d) { Move-Item $d "$d.backup_$(Get-Date -Format yyyyMMdd_HHmmss)" -Force }
Copy-Item -Recurse -Force "$t\multichain_manager" $d
Start-Process "C:\Program Files\Electrum\electrum-4.8.2.exe"
```
O instalador também aceita um ZIP já baixado: defina `$env:MCM_ZIP = "C:\caminho\multichain_manager-1.1.2.zip"`
antes de rodar (ele não baixa nada da internet nesse modo).

### Instalação — Opção A (recomendada, plugin interno)
Feche o Electrum e, no PowerShell **como Administrador**:
```powershell
Copy-Item -Recurse -Force .\multichain_manager\ "C:\Program Files\Electrum\_internal\electrum\plugins\multichain_manager\"
Remove-Item -Recurse -Force "C:\Program Files\Electrum\_internal\electrum\plugins\multichain_manager\tests" -ErrorAction SilentlyContinue
```
Depois abra o Electrum → Configurações → Configurar plugins → **MultiChain Wallet Manager** → Habilitar.


### Instalação — Opção B (ZIP externo)
Use `multichain_manager\dist\multichain_manager-1.1.2.zip` em Configurações → Plugins → Adicionar
plugin. O Electrum 4.8.x exige a senha de autorização de plugins; o `__init__.py` instala um
localizador próprio de subpacotes para o plugin funcionar dentro do ZIP.

### Uso no Electrum
Menu **Carteira → MultiChain Manager** (ou aba *MultiChain Manager*):
1. Cole WIF/hex → **Registrar chaves** (ou **Carregar da carteira Electrum aberta** / **Importar CSV**).
   O plugin converte WIF→hex, deriva endereços e carrega tudo sozinho.
2. Com **100% carregado**, a verificação de TX inicia automaticamente (caixa marcada) ou pelo botão
   **2. Verificar TX (todas as redes)**.
3. **Relatório de auditoria** → salvar `.txt`.
4. **3. Limpeza (simulação → real)** → mostra elegíveis; confirmação dupla; backup; remove só do
   banco do plugin.

### Limitações conhecidas (importantes para a regra 100%)
- O Chainlist tem ~1.855 redes mainnet; apenas ~274 têm indexador de histórico público acessível
  (Blockscout/Routescan). Nas demais o RPC confirma nonce/saldo/código, mas **sem indexador o
  resultado é inconclusivo** (não exclui). Em Configurações há o botão
  *"Apenas redes com indexador de histórico"* para restringir a consulta a redes conclusivas.
- Blockscout de ETH/Base/Optimism/Polygon/Arbitrum pode retornar 403 (Cloudflare) para IPs de
  datacenter; em rede doméstica costuma responder. Se 403 => inconclusivo.
- TronGrid limita requisições por IP (HTTP 429); o Tronscan responde e é o indexador autoritativo
  do TRON (TronGrid é confirmação opcional).
- `eth_getTransactionCount` (nonce) só cobre transações **enviadas**; saldo cobre recebimentos
  não gastos. Histórico recebido e totalmente gasto só o indexador detecta — por isso o
  indexador é obrigatório para "clean".

### Segurança
- O banco do plugin (`~/.multichain_manager/registry.db`) guarda chaves em hex/WIF: trate como
  dinheiro físico e nunca envie para a nuvem.
- Nenhuma tela pede a seed mnemônica.
- Consultas externas são somente leitura e enviam apenas endereços públicos (Electrum/Esplora/
  TronGrid/Tronscan/RPC/indexadores). Chaves privadas nunca saem do computador.

---

## Estrutura do repositório

```
tronwif/                    plugin TRX toolbox (6 arquivos: manifest, __init__, tron, qt,
                            trx_address_list [corrigido], trx_history_list)
multichain_manager/         plugin MultiChain Wallet Manager
  manifest.json __init__.py qt.py
  core/      db keys btc_base btc_utils keccak btc_providers wallet_registry
             wallet_scanner transaction_analyzer cleanup_manager audit_manager
             scheduler service
  chains/    chainlist_registry rpc_manager evm_adapter ethereum_adapter
             trx_adapter networks
  gui/       dashboard wallet_table network_status settings
  database/  storage models
  data/      evm_indexers.json
  tests/     test_trx test_evm test_scanner test_cleanup test_service
  trx_fix/   trx_address_list.py (cópia corrigida para aplicar ao tronwif instalado)
  dist/      multichain_manager-1.1.2.zip
  instalar_plugin.ps1  aplicar_correcao_trx.ps1  README_MULTICHAIN.md  CHANGELOG.md
image/                      capturas do README do TronWif
```

## Testes

```bash
python -m unittest multichain_manager.tests.test_trx multichain_manager.tests.test_evm \
  multichain_manager.tests.test_scanner multichain_manager.tests.test_cleanup \
  multichain_manager.tests.test_service
```
(20 testes, sem dependências externas.)

## Licença
MIT — mesma do Electrum.

Pix do autor: qrodrigob@gmail.com
