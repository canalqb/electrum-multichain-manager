#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Normalizacao de chaves privadas e derivacao de enderecos BTC / ETH / TRX.

Aceita WIF comprimido ou nao comprimido, hex (64) com ou sem 0x, decimal e textos
no formato de importacao do Electrum (ex.: "p2wpkh:L1...").
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
try:
    from . import btc_base as bu  # noqa: E402
    from . import btc_utils as U   # noqa: E402
    from .keccak import keccak256  # noqa: E402
except ImportError:  # execucao direta / testes fora do pacote
    if HERE not in sys.path:
        sys.path.insert(0, HERE)
    import btc_base as bu  # noqa: E402
    import btc_utils as U   # noqa: E402
    from keccak import keccak256  # noqa: E402

_PREFIXES = ("p2pkh", "p2wpkh-p2sh", "p2wpkh", "p2sh", "p2wsh", "p2tr")


def parse_key(text):
    """Retorna (priv_hex_64, origem) ou lanca ValueError."""
    if text is None:
        raise ValueError("chave vazia")
    t = str(text).strip()
    if ":" in t:
        prefix, rest = t.split(":", 1)
        if prefix.strip().lower() in _PREFIXES:
            t = rest.strip()
    if not t:
        raise ValueError("chave vazia")
    low = t.lower()
    if low.startswith("0x"):
        low = low[2:]
    if len(low) == 64 and all(c in "0123456789abcdef" for c in low):
        k = int(low, 16)
        if not (1 <= k < bu.N):
            raise ValueError("chave fora do intervalo secp256k1")
        return "%064x" % k, "hex"
    if t.isdigit():
        k = int(t)
        if not (1 <= k < bu.N):
            raise ValueError("chave fora do intervalo secp256k1")
        return "%064x" % k, "decimal"
    # WIF (base58check, payload 0x80 + 32 bytes [+ 0x01])
    try:
        k, compressed = bu.wif_decode(t)
    except Exception as exc:
        raise ValueError("WIF invalido: %s" % exc)
    if not (1 <= k < bu.N):
        raise ValueError("chave fora do intervalo secp256k1")
    return "%064x" % k, ("wif_c" if compressed else "wif_u")


def _eth_address_from_xy(x, y):
    pub = b"\x04" + x.to_bytes(32, "big") + y.to_bytes(32, "big")
    return "0x" + keccak256(pub[1:])[-20:].hex()


def _eth_address(k):
    x, y = bu.pubkey_from_priv(k)
    return _eth_address_from_xy(x, y)


def _trx_address(eth_addr):
    raw = b"\x41" + bytes.fromhex(eth_addr[2:])
    return bu.b58check_encode(raw)


def derive_all(priv_hex):
    """Deriva tudo que eh derivavel de uma chave privada secp256k1.

    A multiplicacao k*G eh feita UMA vez e reaproveitada para BTC (5 tipos),
    ETH/EVM e TRON.
    """
    k = int(priv_hex, 16)
    x, y = bu.pubkey_from_priv(k)
    btc = U.addresses_from_xy(x, y)
    out = {
        "priv_hex": "%064x" % k,
        "wif_c": bu.wif_from_priv(k, True),
        "wif_u": bu.wif_from_priv(k, False),
        "btc": {},
        "btc_scripthash": {},
    }
    for typ, (addr, script) in btc.items():
        out["btc"][typ] = addr
        out["btc_scripthash"][typ] = U.scripthash(script)
    out["eth_address"] = _eth_address_from_xy(x, y)
    out["trx_address"] = _trx_address(out["eth_address"])
    return out
