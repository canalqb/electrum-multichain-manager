#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Orquestrador do MultiChain Wallet Manager.

Fluxo obrigatorio (pedido pelo usuario):
  1) INGESTAO: recebe WIF/hex (colados, CSV, chaves da carteira Electrum aberta).
     Cada chave eh convertida para hexadecimal e derivada em:
        - 5 enderecos BTC (p2pkh, p2pkh_u, p2wpkh, p2wpkh-p2sh, p2tr) + scripthashes
        - endereco ETH/EVM (mesmo endereco em todas as redes EVM)
        - endereco TRX
     e gravada no banco com load_state='pending'.
  2) CARREGAMENTO (load_all): deriva e grava TODOS os enderecos das chaves pendentes.
     A verificacao de tx SOMENTE inicia quando 100% das chaves estao com
     load_state='loaded' (nenhuma pendente e nenhuma com erro).
  3) VERIFICACAO (verify_all): consulta BTC (multi-fonte), TRON e TODAS as redes EVM
     selecionadas. Grava veredictos por rede e veredicto final por chave:
       'tx' (preservar), 'clean' (elegivel), 'inconclusive' (preservar).
  4) LIMPEZA: simulacao por padrao; exclusao real apenas com confirmacao, backup e
     revalidacao imediata das chaves 'clean'.

Todos os metodos publicos sao seguros para chamar de uma thread de fundo; a
interface recebe eventos via callbacks (progress, phase, done).
"""
import os
import threading
import time

from .db import Store, DEFAULT_DIR
from .wallet_registry import WalletRegistry
from . import transaction_analyzer as ta
from .cleanup_manager import CleanupManager
from ..chains.chainlist_registry import ChainlistRegistry
from ..chains.networks import select_chains, DEFAULT_EVM_ENABLED


class Service:
    def __init__(self, db_path=None, cache_path=None, backup_dir=None):
        self.store = Store(db_path)
        self.registry = WalletRegistry(self.store)
        self.cleanup = CleanupManager(self.store, backup_dir=backup_dir)
        self.chainlist = ChainlistRegistry(cache_path=cache_path)
        self._running_lock = threading.Lock()
        self._cancel = threading.Event()

    # ---------------- configuracao ----------------
    def ensure_chains(self, force=False):
        """Carrega o registro Chainlist. Sem force=True usa apenas cache local
        (seguro para chamar da thread da interface)."""
        try:
            if force:
                return self.chainlist.refresh(force=True)
            return self.chainlist.load_cached()
        except Exception:
            return len(self.chainlist.chains)

    def set_evm_chain_ids(self, chain_ids):
        self.store.set_meta("evm_chain_ids", [int(x) for x in chain_ids])

    def get_evm_chain_ids(self):
        """[] (padrao nao configurado) => TODAS as redes mainnet do Chainlist
        (com fallback para as redes iniciais se o registro nao estiver em cache).
        Lista nao vazia => somente as redes informadas."""
        ids = self.store.get_meta("evm_chain_ids")
        if ids is None:
            return []
        return ids

    def _fallback_chain(self, cid):
        from ..chains.chainlist_registry import INITIAL_CHAINS, PUBLIC_RPC_OVERRIDES
        cid = int(cid)
        return {
            "chainId": cid,
            "name": INITIAL_CHAINS.get(cid, "chain-%d" % cid),
            "isTestnet": False,
            "nativeCurrency": {},
            "rpcs": list(PUBLIC_RPC_OVERRIDES.get(cid, [])),
            "explorers": [],
        }

    def selected_chains(self, allow_download=False):
        """Redes EVM a consultar. Se o registro Chainlist nao estiver em cache,
        usa as redes iniciais com RPCs publicos conhecidos (nunca bloqueia a UI)."""
        self.ensure_chains(force=allow_download)
        ids = self.get_evm_chain_ids()
        if not ids:
            chains = [c for c in self.chainlist.all_chains(include_testnets=False)
                      if c.get("rpcs") or c.get("explorers")]
            if chains:
                return chains
            return [self._fallback_chain(cid) for cid in DEFAULT_EVM_ENABLED]
        chains = []
        for cid in ids:
            c = self.chainlist.get(cid) if self.chainlist.chains else None
            chains.append(c if c else self._fallback_chain(cid))
        return chains

    def indexed_chain_ids(self):
        """Redes EVM com indexador de historico conhecido (Blockscout/Routescan)
        presentes no Chainlist. Sao as unicas onde 'sem tx' pode ser comprovado."""
        from ..chains.evm_adapter import load_indexers
        self.ensure_chains(force=False)
        idx = load_indexers()
        bs = idx.get("blockscout_hosts") or {}
        rs = set(idx.get("routescan_chains") or [])
        cand = set(int(x) for x in bs.keys()) | rs
        known = [int(c["chainId"]) for c in self.chainlist.all_chains(include_testnets=False)] if self.chainlist.chains else []
        if known:
            return sorted(c for c in cand if c in set(known))
        # sem cache do Chainlist: devolve a lista de cobertura mesmo assim
        return sorted(cand)

    def expected_evm_ids(self):
        return [int(c["chainId"]) for c in self.selected_chains(allow_download=False)]

    # ---------------- 1) ingestao ----------------
    def add_keys(self, text=None, wifs=None, source="", origin="user"):
        new = dup = inv = 0
        errs = []
        if text:
            a, b, c, e = self.registry.add_text_keys(text, source=source, origin=origin)
            new += a; dup += b; inv += c; errs += e
        if wifs:
            a, b, c, e = self.registry.add_text_keys("\n".join(wifs), source=source, origin=origin)
            new += a; dup += b; inv += c; errs += e
        return {"new": new, "duplicate": dup, "invalid": inv, "errors": errs}

    def add_open_wallet_keys(self, wif_list, wallet_label=""):
        """Chamado pela interface com os WIFs exportados da carteira Electrum aberta."""
        return self.add_keys(wifs=wif_list, source=wallet_label or "electrum", origin="electrum")

    # ---------------- 2) carregar 100% ----------------
    def load_all(self, progress=None, cancel=None):
        """Deriva enderecos de TODAS as chaves pendentes. Retorna dict contagens."""
        loaded, errors = self.registry.load_pending(progress=progress, cancel=cancel)
        c = self.store.counts()
        return {"loaded": loaded, "errors": errors, "pending": c["pending"],
                "total": c["keys"]}

    def is_fully_loaded(self):
        c = self.store.counts()
        return c["keys"] > 0 and c["pending"] == 0 and c["errors"] == 0

    # ---------------- 3) verificacao ----------------
    def verify_all(self, progress=None, cancel=None, only_uncertain=False,
                   btc_workers=8, evm_workers=10, trx_workers=4, timeout=12,
                   use_esplora=True, use_bci=False, etherscan_api_key=None):
        """Verifica TODAS as chaves carregadas. Nao faz nada se nem todas estiverem carregadas."""
        if not self.is_fully_loaded():
            raise RuntimeError("carregamento incompleto: carregue 100%% das chaves antes de verificar")
        self._cancel.clear()
        cancel_fn = cancel or self._cancel.is_set
        rows = self.store.loaded_keys()
        priv_hexes = [r["priv_hex"] for r in rows]
        if only_uncertain:
            keep = []
            for ph in priv_hexes:
                kv = self.store.get_meta("key_verdict_" + ph, None)
                if kv is None or kv != "tx":
                    keep.append(ph)
            priv_hexes = keep
        if not priv_hexes:
            return {"checked": 0}
        # expectativa de redes EVM (para checagem final). Em thread de fundo,
        # permite atualizar o Chainlist caso ainda nao exista cache local.
        if not self.chainlist.chains:
            try:
                self.ensure_chains(force=True)
            except Exception:
                pass
        chains = self.selected_chains()
        expected_ids = [int(c["chainId"]) for c in chains]
        self.store.set_meta("evm_expected_chains", expected_ids)

        total_steps = len(priv_hexes)
        if progress:
            progress("start", 0, total_steps)

        # BTC
        btc_res = ta.analyze_btc_keys(self.store, priv_hexes, progress=progress,
                                      cancel=cancel_fn, timeout=timeout,
                                      workers=btc_workers, use_esplora=use_esplora,
                                      use_bci=use_bci)
        # TRX
        trx_res = ta.analyze_trx_keys(self.store, priv_hexes, progress=progress,
                                      cancel=cancel_fn, timeout=timeout, workers=trx_workers)
        # EVM
        evm_res = ta.analyze_evm_keys(self.store, priv_hexes, chains, progress=progress,
                                      cancel=cancel_fn, timeout=timeout, workers=evm_workers,
                                      etherscan_api_key=etherscan_api_key)

        summary = {"tx": 0, "clean": 0, "inconclusive": 0}
        for ph in priv_hexes:
            bv = self.store.get_btc_verdict(ph)
            tr = trx_res.get(ph)
            trx_state = tr[0] if tr else None
            ev = evm_res.get(ph) or {}
            verdict, reason = ta.key_verdict(
                (bv["verdict"],) if bv else None, trx_state, ev, expected_ids)
            self.store.save_key_verdict(ph, verdict, reason)
            self.store.set_meta("key_verdict_" + ph, verdict)
            summary[verdict] = summary.get(verdict, 0) + 1
            if progress:
                progress("verdict", 0, 0)
        if progress:
            progress("done", total_steps, total_steps)
        self.store.set_meta("last_verify", time.time())
        return summary

    # ---------------- 4) limpeza ----------------
    def cleanup_simulate(self):
        return self.cleanup.run(simulate=True)

    def cleanup_real(self, confirm_callback=None):
        return self.cleanup.run(simulate=False, confirm_callback=confirm_callback)

    # ---------------- relatorio ----------------
    def dashboard(self):
        c = self.store.counts()
        rows = self.store.loaded_keys()
        by_chain = {}
        for r in rows:
            ph = r["priv_hex"]
            for cid, v in self.store.evm_verdicts_for(ph).items():
                d = by_chain.setdefault(cid, {"tx": 0, "clean": 0, "inconclusive": 0})
                d[v["verdict"]] = d.get(v["verdict"], 0) + 1
        return {"counts": c, "by_chain": by_chain,
                "evm_expected": self.expected_evm_ids(),
                "fully_loaded": self.is_fully_loaded()}
