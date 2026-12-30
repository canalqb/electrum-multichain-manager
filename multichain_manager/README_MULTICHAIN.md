# MultiChain Wallet Manager — plugin Electrum (4.8.x)

Plugin para Electrum que:

1. **Corrige o travamento** do botão "Importar da carteira" do plugin TRX (`tronwif`) —
   correção em `trx_fix/trx_address_list.py` (3 defeitos: widgets Qt em thread
   secundária, `TaskThread.add` com callback na posição errada, sobrescrita de
   `self._thread`).
2. **Registra chaves privadas** (WIF comprimido/não comprimido, hex com/sem `0x`,
   decimal) coladas, importadas de CSV ou exportadas da carteira Electrum aberta.
   Cada WIF é **automaticamente convertido para hexadecimal** (64 chars) e derivado em:
   - **BTC**: `p2pkh` (comprimida), `p2pkh_u` (não comprimida), `p2wpkh`,
     `p2wpkh-p2sh`, `p2tr` + scripthash de cada um;
   - **EVM**: o mesmo endereço `0x...` em **todas as redes do Chainlist** (rpcs.json);
   - **TRON**: endereço `T...` (TRX + TRC-20).
3. **Carrega 100% antes de verificar**: a verificação de transações só inicia quando
   todas as chaves estão com `load_state='loaded'` (nenhuma pendente/erro).
4. **Consulta TX multi-fonte**:
   - BTC: consenso entre **6 servidores Electrum** (blockstream, emzy, erbium, fulcrum,
     lukechilds, qtornado) + **Esplora** (blockstream.info e mempool.space) +
     confirmação opcional blockchain.info. Só é "sem tx" quando todos os 5 tipos de
     endereço estão zerados em todas as fontes respondentes; qualquer erro => inconclusivo.
   - TRON: **Tronscan** (tx normais + TRC20, autoritativo) + TronGrid (confirmação).
   - EVM: RPC público em rotação (`eth_getTransactionCount`, `eth_getBalance`,
     `eth_getCode`) + indexadores de histórico (Blockscout `/api/v2/addresses/<a>/counters`,
     Routescan, opcional Etherscan V2 com chave) + `data/evm_indexers.json` com as
     redes que têm indexador conhecido.
5. **Regra de exclusão 100%**: uma chave só é elegível se TODAS as redes/tipos
   consultados responderam "zero tx". Qualquer erro/timeout/rede sem indexador/consulta
   pendente => **inconclusivo => preservar**. A exclusão é sempre precedida de
   simulação, confirmação explícita, backup JSON (`~/.multichain_manager/backups/`)
   e revalidação imediata (`CleanupManager.recheck_verdict`).
6. **Auditoria**: tabela `audit` no SQLite `~/.multichain_manager/registry.db` e
   relatório em texto/JSON no painel.

## Uso

Abra o Electrum → menu **Carteira → MultiChain Manager** (ou aba "MultiChain Manager"):

1. Cole WIF/hex em "Chaves" e clique **Registrar chaves** — ou use
   **Carregar da carteira Electrum aberta** / **Importar CSV**.
   O plugin converte WIF→hex, deriva endereços BTC (5 tipos), EVM e TRX e **carrega
   tudo automaticamente**.
2. Quando o estado mostrar **100% carregado**, a verificação inicia sozinha
   (opção "Verificar TX automaticamente após carregar 100%") ou pelo botão
   **2. Verificar TX (todas as redes)**.
3. Botão **Relatório de auditoria** exporta o texto.
4. **3. Limpeza (simulação → real)**: mostra quantas chaves são 100% sem tx; pede
   confirmação dupla; grava backup; remove do banco do plugin (não altera a carteira
   Electrum) apenas as chaves revalidadas como `clean`.

## Instalação automática (um comando)

Feche o Electrum e cole no PowerShell (normal — o instalador pede Administrador sozinho):

```powershell
irm https://raw.githubusercontent.com/canalqb/electrum-multichain-manager/main/instalar.ps1 | iex
```

Ou clique duas vezes em `instalar.bat` (na raiz do repositório ou ao lado do plugin). O instalador baixa o ZIP mais
recente do repositório, copia para
`C:\Program Files\Electrum\_internal\electrum\plugins\multichain_manager`,
aplica a correção do `tronwif` (com backup), habilita `plugins.multichain_manager.enabled`
no config **sem BOM** e abre o Electrum.

## Instalação manual (Opção A — pasta)

Copie a pasta `multichain_manager` para
`C:\Program Files\Electrum\_internal\electrum\plugins\multichain_manager`
(PowerShell como Administrador), habilite em Electrum → Configurações → Configurar
plugins → procure "MultiChain Wallet Manager" → Habilitar, e reinicie o Electrum.

## Instalação manual (Opção B — ZIP externo)

Use `dist/multichain_manager-1.0.0.zip` em Configurações → Plugins → Adicionar plugin
(exige a senha de autorização de plugins do Electrum 4.8.x).

### Correção do tronwif (travamento)
Copie `trx_fix/trx_address_list.py` sobre
`C:\Program Files\Electrum\_internal\electrum\plugins\tronwif\trx_address_list.py`
com `aplicar_correcao_trx.ps1` (elevado). Ele faz backup do original antes.

## Limitações (importantes para a regra 100%)

- O Chainlist tem ~1.900 redes mainnet; **apenas ~270 têm indexador de histórico
  público acessível** (Blockscout/Routescan). Nas demais, o RPC confirma nonce/saldo/
  código, mas **sem indexador o resultado é inconclusivo** (não exclui).
- `eth_getTransactionCount` (nonce) só cobre transações **enviadas** pela conta; saldo
  cobre recebimentos não gastos. Histórico recebido e totalmente gasto só é detectável
  pelo indexador. Por isso o indexador é obrigatório para "clean".
- Blockscout de Ethereum/Base/Optimism/Polygon/Arbitrum/Celo zksync etc. bloqueia
  IPs de datacenter (Cloudflare 403) em algumas redes; no seu computador doméstico
  costuma responder. Se 403, a rede fica inconclusiva (não exclui).
- TRON: TronGrid limita requisições por IP (429); Tronscan responde — a confirmação
  TronGrid é opcional.
- O banco do plugin contém chaves privadas em `~/.multichain_manager/registry.db`
  (fora da pasta do Electrum). Trate como dinheiro físico; não envie para a nuvem.

## Estrutura

```
multichain_manager/
  manifest.json  __init__.py  qt.py
  core/   db.py keys.py btc_base.py btc_utils.py keccak.py btc_providers.py
          wallet_registry.py wallet_scanner.py transaction_analyzer.py
          cleanup_manager.py audit_manager.py scheduler.py service.py
  chains/ chainlist_registry.py rpc_manager.py evm_adapter.py ethereum_adapter.py
          trx_adapter.py networks.py
  gui/    dashboard.py wallet_table.py network_status.py settings.py
  database/ storage.py models.py
  data/   evm_indexers.json
  tests/  test_trx.py test_evm.py test_scanner.py test_cleanup.py test_service.py
  trx_fix/trx_address_list.py
  dist/   multichain_manager-1.0.0.zip
```
