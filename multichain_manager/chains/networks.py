#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Selecao das redes EVM consultadas.

Por padrao: TODAS as redes mainnet do Chainlist (rpcs.json). O usuario pode
restringir (ex.: so as 8 redes iniciais) nas configuracoes. O registro da
cobertura fica no banco; rede sem indexador => resultado inconclusivo, portanto
nunca autoriza exclusao.
"""
import json
import os

from .chainlist_registry import ChainlistRegistry, INITIAL_CHAINS

DEFAULT_EVM_ENABLED = [1, 42161, 10, 8453, 137, 324, 59144, 534352]


def select_chains(registry, chain_ids=None, include_all_mainnets=True):
    """Retorna a lista de dicts de rede a consultar."""
    if chain_ids:
        out = []
        for cid in chain_ids:
            c = registry.get(int(cid))
            if c:
                out.append(c)
        return out
    if include_all_mainnets:
        return [c for c in registry.all_chains(include_testnets=False)
                if c.get("rpcs") or c.get("explorers")]
    out = []
    for cid in INITIAL_CHAINS:
        c = registry.get(cid)
        if c:
            out.append(c)
    return out
