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
    def add_text_keys(self, text, source="", origin="user"):
        """Recebe texto com uma ou mais chaves (WIF/hex/decimal, um por linha,
        separadas por virgula/ponto-e-virgula/espaco) e registra. Retorna
        (novas, duplicadas, invalidas, erros[list])."""
        tokens = []
        for raw in (text or "").replace(",", "\n").replace(";", "\n").replace("\t", "\n").split("\n"):
            for part in raw.split():
                if part.strip():
                    tokens.append(part.strip())
        new = dup = 0
        errors = []
        newly_added = []
        for tok in tokens:
            try:
                priv_hex, src = keys.parse_key(tok)
            except Exception as e:
                errors.append("%s: %s" % (tok[:24], str(e)[:60]))
                continue
            # ja presente?
            if self.store.get_key(priv_hex) is not None:
                dup += 1
                continue
            d = keys.derive_all(priv_hex)
            if self.store.add_key(priv_hex, d["wif_c"], d["wif_u"], d["eth_address"],
                                  d["trx_address"], source=source or src, origin=origin):
                new += 1
                newly_added.append(priv_hex)
            else:
                dup += 1
        return new, dup, len(errors), errors

    def add_from_wif_list(self, wifs, source="", origin="electrum"):
        return self.add_text_keys("\n".join(wifs), source=source, origin=origin)

    # ---------- carregamento (derivacao de enderecos + gravacao em btc_addresses) ----------
    def load_pending(self, progress=None, cancel=None):
        """Deriva TODOS os enderecos das chaves pendentes. Retorna (carregadas, erros)."""
        pending = self.store.pending_keys()
        total = len(pending)
        done = 0
        loaded = 0
        errors = 0
        for row in pending:
            if cancel and cancel():
                break
            try:
                priv_hex = row["priv_hex"]
                d = keys.derive_all(priv_hex)
                addrs = {}
                for kind, addr in d["btc"].items():
                    addrs[kind] = (addr, d["btc_scripthash"][kind])
                self.store.mark_loaded(priv_hex, addrs)
                loaded += 1
            except Exception as e:
                self.store.mark_load_error(row["priv_hex"], str(e))
                errors += 1
            done += 1
            if progress:
                progress(done, total)
        return loaded, errors

    def load_state_counts(self):
        return self.store.counts()
