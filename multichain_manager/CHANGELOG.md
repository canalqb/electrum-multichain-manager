# Changelog — MultiChain Wallet Manager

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
