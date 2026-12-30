# Changelog — MultiChain Wallet Manager

## 1.1.2 — 2026-12-30

- Se a montagem do painel falhar por qualquer motivo, `qt.py` cria a aba mesmo assim
  com uma mensagem de erro e grava o traceback em `~/.multichain_manager/plugin.log`
  (a aba nunca mais "some"; antes um erro de formatação a deixava de fora).

## 1.1.1 — 2026-12-30

- Nova aba **"ETH e Camadas"** no painel: para cada chave carregada mostra o endereço
  ETH/EVM e o resultado por rede (Ethereum, Arbitrum, Optimism, Base, Polygon, zkSync Era,
  Linea, Scroll, Avalanche, Mantle, Gnosis) + resumo das demais redes EVM e o veredicto.
  Atualiza sozinha a cada 3 s quando visível.
- `Dashboard` não chama mais `refresh()` no construtor (o `qt.py` chama dentro de
  try/except e grava diagnóstico em `~/.multichain_manager/plugin.log`), evitando que
  um erro de formatação impeça a criação da aba.

## 1.1.0 — 2026-12-30

- Corrige o `TypeError: not enough arguments for format string` no painel
  (`lbl_protect`, literal `100%` dentro de string formatada com `%` sem escape).
- A aba **MultiChain Manager** agora importa automaticamente, em segundo plano, as
  chaves da carteira Electrum aberta (como o "Endereços TRX" do tronwif):
  exporta os WIFs em QThread, registra em lote, deriva e encadeia o carregamento/verificação.
  Um timer (8 s) detecta endereços recém-importados na carteira e registra sem travar a UI.
  Carteira com senha: pede a senha uma vez (guarda só em memória até fechar a carteira).
- Importação de chaves coladas, de CSV e da carteira aberta passou a rodar em segundo
  plano (Worker/QThread), com progresso e botão Cancelar; a interface não trava mais.
- `refresh()` deixou de ser O(n²) (agregado `evm_chain_totals()` + apenas as últimas 500
  chaves na tabela; títulos indicam a quantidade total).
- EVM muito mais rápido: consulta indexador primeiro (vê tx e economiza RPC), RPC limitado
  a 3 URLs por rede com timeout ≤8 s, pool de 24 workers; zkSync (324) usa o explorador
  oficial (API compatível Etherscan); removidos 3 hosts Blockscout mortos (324 antigo,
  5108, 892). Scan completo das ~1.855 redes: ~3 min/chave (antes >12 min).
- Inserção em lote no SQLite (`add_keys_bulk`, `mark_loaded_many`) e derivação de chaves
  em ~1,0 ms (reaproveita k·G). Reconsulta automática só das chaves sem veredicto/inconclusivas.

## 1.0.0 — 2026-12-30

- Novo plugin **MultiChain Wallet Manager** (`multichain_manager`) para Electrum 4.8.2.
- Registro de chaves WIF (comprimido/não comprimido), hex e decimal; WIF → hex automático
  e derivação de BTC (p2pkh, p2pkh_u, p2wpkh, p2wpkh-p2sh, p2tr), EVM (0x...) e TRX (T...).
- Carregamento obrigatório de 100% das chaves antes de iniciar a verificação de transações.
- Consulta BTC multi-fonte: consenso de 6 servidores Electrum + Esplora (Blockstream e
  mempool.space) + blockchain.info opcional.
- Consulta EVM: RPC público em rotação + Blockscout/Routescan (266+9 redes mapeadas em
  `data/evm_indexers.json`) + Etherscan V2 opcional; cobertura Chainlist completa.
- Consulta TRON: Tronscan (tx + TRC-20) + TronGrid (confirmação opcional).
- Regra 100%: só é "sem transações" quando TODAS as redes/tipos consultados responderam
  zero; qualquer erro/timeout/rede sem indexador/consulta pendente => inconclusivo => preservar.
- Exclusão segura: simulação → confirmação → backup JSON → revalidação; atua só no banco do
  plugin (`~/.multichain_manager/registry.db`), nunca na carteira Electrum.
- Auditoria em SQLite + relatório texto/JSON; agendador opcional; 20 testes unitários.
- Correção do travamento do botão "Importar da carteira" do plugin TronWif (3 defeitos:
  widgets Qt em thread secundária, callback de erro no lugar errado, sobrescrita de thread).
