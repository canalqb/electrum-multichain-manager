#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Inventario das carteiras/chaves conhecidas pelo MultiChain Manager.

Cada "carteira" aqui eh uma chave privada (WIF/hex) importada ou encontrada na
carteira Electrum aberta. Estados possiveis (unica fonte de verdade):
    pending      -> chave inserida, ainda nao derivada/indexada
    error        -> falha ao derivar/indexar (nunca excluir)
    loaded       -> enderecos BTC/EVM/TRX derivados e gravados
    tx           -> alguma rede/tipo viu tx (preservar)
    clean        -> TODAS as redes/tipos consultados disseram zero (elegivel, so em simulacao)
    inconclusive -> qualquer duvida (preservar)
"""
from . import keys

BTC_KINDS = ("p2pkh", "p2pkh_u", "p2wpkh", "p2wpkh_p2sh", "p2tr")


class WalletRegistry:
    def __init__(self, store):
        self.store = store

    # ---------- entrada de chaves ----------
    def add_text_keys(self, text, source="", origin="user", progress=None, cancel=None):
        """Recebe texto com uma ou mais chaves (WIF/hex/decimal, um por linha,
        separadas por virgula/ponto-e-virgula/espaco/tab) e registra. Retorna
        (novas, duplicadas, invalidas, erros[list])."""
        tokens = []
        for raw in (text or "").replace(",", "\n").replace(";", "\n").replace("\t", "\n").split("\n"):
            for part in raw.split():
                if part.strip():
                    tokens.append(part.strip())
        return self.add_tokens(tokens, source=source, origin=origin,
                               progress=progress, cancel=cancel)

    def add_wif_list(self, wifs, source="", origin="electrum", progress=None, cancel=None):
        return self.add_tokens([w for w in (wifs or []) if w], source=source, origin=origin,
                               progress=progress, cancel=cancel)

    def add_tokens(self, tokens, source="", origin="user", progress=None, cancel=None):
        """Registra uma lista de chaves ja separadas. Usa insercao em lote no SQLite
        (rapido mesmo com dezenas de milhares de chaves)."""
        total = len(tokens)
        new = dup = 0
        errors = []
        known = self.store.all_priv_hexes()
        rows = []
        seen = set()
        for i, tok in enumerate(tokens):
            if cancel and cancel():
                break
            try:
                priv_hex, src = keys.parse_key(tok)
            except Exception as e:
                errors.append("%s: %s" % (str(tok)[:24], str(e)[:60]))
            else:
                if priv_hex in known or priv_hex in seen:
                    dup += 1
                else:
                    try:
                        d = keys.derive_all(priv_hex)
                    except Exception as e:
                        errors.append("%s: %s" % (priv_hex[:16], str(e)[:60]))
                    else:
                        seen.add(priv_hex)
                        rows.append((priv_hex, d["wif_c"], d["wif_u"], d["eth_address"],
                                     d["trx_address"], source or src, origin))
            if progress and (i % 100 == 0 or i + 1 == total):
                progress(i + 1, total)
        if rows:
            new = self.store.add_keys_bulk(rows)
            dup += len(rows) - new
        return new, dup, len(errors), errors

    def add_from_wif_list(self, wifs, source="", origin="electrum"):
        return self.add_wif_list(wifs, source=source, origin=origin)

    # ---------- carregamento (derivacao de enderecos + gravacao em btc_addresses) ----------
    def load_pending(self, progress=None, cancel=None):
        """Deriva TODOS os enderecos das chaves pendentes. Retorna (carregadas, erros)."""
        pending = self.store.pending_keys()
        total = len(pending)
        done = 0
        loaded = 0
        errors = 0
        batch = []
        for row in pending:
            if cancel and cancel():
                break
            try:
                priv_hex = row["priv_hex"]
                d = keys.derive_all(priv_hex)
                addrs = {}
                for kind, addr in d["btc"].items():
                    addrs[kind] = (addr, d["btc_scripthash"][kind])
                batch.append((priv_hex, addrs, d["eth_address"], d["trx_address"]))
                loaded += 1
            except Exception as e:
                self.store.mark_load_error(row["priv_hex"], str(e))
                errors += 1
            done += 1
            if len(batch) >= 200:
                self.store.mark_loaded_many(batch)
                batch = []
            if progress:
                progress(done, total)
        if batch:
            self.store.mark_loaded_many(batch)
        return loaded, errors

    def load_state_counts(self):
        return self.store.counts()
