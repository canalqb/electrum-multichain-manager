#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Adaptador Ethereum (chainId 1) — reusa o adaptador EVM multi-provedor.

Mantido como modulo separado por compatibilidade com a estrutura planejada:
  from chains.ethereum_adapter import query_ethereum
"""
from . import evm_adapter
from .chainlist_registry import ChainlistRegistry

ETHEREUM_CHAIN_ID = 1


def query_ethereum(address, registry=None, timeout=12, etherscan_api_key=None):
    """Consulta UM endereco na Ethereum mainnet. Retorna o mesmo dict de evm_adapter."""
    if registry is None:
        registry = ChainlistRegistry()
        registry.ensure = None
        if not registry.chains:
            registry.refresh()
    chain = registry.get(ETHEREUM_CHAIN_ID)
    if not chain:
        return {"chainId": ETHEREUM_CHAIN_ID, "chain": "Ethereum", "address": address,
                "status": "inconclusive", "detail": "rede nao encontrada no Chainlist",
                "rpc": None, "indexers": []}
    return evm_adapter.query_address(chain, address, timeout=timeout,
                                     etherscan_api_key=etherscan_api_key)
