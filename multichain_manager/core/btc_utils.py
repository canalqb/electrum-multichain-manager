#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Extensoes Bitcoin usadas pelo Hunter: bech32/bech32m, P2WPKH, P2SH-P2WPKH, P2TR e scripthash Electrum.

Reaproveita btc_utils.py (secp256k1/RIPEMD160/Base58/WIF) que esta na pasta pai.
"""
import hashlib
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
try:
    from . import btc_base as bu  # noqa: E402
except ImportError:  # execucao direta / testes fora do pacote
    if HERE not in sys.path:
        sys.path.insert(0, HERE)
    import btc_base as bu  # noqa: E402

# ---- bech32 / bech32m ----
CHARSET = "qpzry9x8gf2tvdw0s3jn54khce6mua7l"
CHARSET_REV = {c: i for i, c in enumerate(CHARSET)}


def _bech32_polymod(values):
    GEN = [0x3b6a57b2, 0x26508e6d, 0x1ea119fa, 0x3d4233dd, 0x2a1462b3]
    chk = 1
    for v in values:
        b = chk >> 25
        chk = (chk & 0x1ffffff) << 5 ^ v
        for i in range(5):
            chk ^= GEN[i] if ((b >> i) & 1) else 0
    return chk


def _bech32_hrp_expand(hrp):
    return [ord(x) >> 5 for x in hrp] + [0] + [ord(x) & 31 for x in hrp]


def _bech32_create_checksum(hrp, data, spec="bech32"):
    const = 1 if spec == "bech32" else 0x2bc830a3
    values = _bech32_hrp_expand(hrp) + data
    polymod = _bech32_polymod(values + [0, 0, 0, 0, 0, 0]) ^ const
    return [(polymod >> 5 * (5 - i)) & 31 for i in range(6)]


def _convertbits(data, frombits, tobits, pad=True):
    acc = 0
    bits = 0
    ret = []
    maxv = (1 << tobits) - 1
    for value in data:
        acc = (acc << frombits) | value
        bits += frombits
        while bits >= tobits:
            bits -= tobits
            ret.append((acc >> bits) & maxv)
    if pad and bits:
        ret.append((acc << (tobits - bits)) & maxv)
    return ret


def bech32_encode_segwit(hrp, witver, witprog):
    spec = "bech32" if witver == 0 else "bech32m"
    data = [witver] + _convertbits(witprog, 8, 5)
    return hrp + "1" + "".join(CHARSET[d] for d in data + _bech32_create_checksum(hrp, data, spec))


# ---- derivacoes a partir da chave privada (int) ----
def pubkey_xy(k):
    return bu.pubkey_from_priv(k)


def pubkey_compressed(k):
    return bu.compressed_pubkey(k)


def hash160_of(b):
    return bu.hash160(b)


def addresses_from_xy(x, y):
    """Enderecos a partir do ponto publico (x, y) — evita recalcular k*G."""
    pub_c = (b"\x02" if y % 2 == 0 else b"\x03") + x.to_bytes(32, "big")
    pub_u = b"\x04" + x.to_bytes(32, "big") + y.to_bytes(32, "big")
    out = {}
    for name, pub in (("p2pkh", pub_c), ("p2pkh_u", pub_u)):
        h = hash160_of(pub)
        out[name] = (bu.b58check_encode(b"\x00" + h), b"\x76\xa9\x14" + h + b"\x88\xac")
    h = hash160_of(pub_c)
    out["p2wpkh"] = (bech32_encode_segwit("bc", 0, h), b"\x00\x14" + h)
    redeem = b"\x00\x14" + h
    rh = hash160_of(redeem)
    out["p2wpkh_p2sh"] = (bu.b58check_encode(b"\x05" + rh), b"\xa9\x14" + rh + b"\x87")
    xonly = x.to_bytes(32, "big")
    out["p2tr"] = (bech32_encode_segwit("bc", 1, xonly), b"\x51\x20" + xonly)
    return out


def addresses_for_priv(k):
    """Retorna dict tipo -> (endereco, scriptPubKey).

    Tipos: p2pkh (comprimida, '1...'), p2pkh_u (nao comprimida, '1...'),
    p2wpkh ('bc1q...'), p2wpkh_p2sh ('3...'), p2tr ('bc1p...').
    """
    x, y = pubkey_xy(k)
    return addresses_from_xy(x, y)


def scripthash(script):
    return hashlib.sha256(script).digest()[::-1].hex()


def wif_to_priv(wif):
    return bu.wif_decode(wif)[0]


def wif_to_addresses(wif):
    """Para a chave privada do WIF, devolve TODAS as formas de endereco derivaveis:
    p2pkh (chave comprimida), p2pkh_u (nao comprimida), p2wpkh, p2wpkh_p2sh e p2tr.
    A chave importa mais que a flag de compressao do WIF: a mesma chave pode ter sido
    usada em enderecos comprimidos e nao comprimidos."""
    k, _compressed = bu.wif_decode(wif)
    return addresses_for_priv(k)


def hex_to_wifs(hexstr):
    """hex (64) -> (wif_compressed, wif_uncompressed)."""
    k = int(hexstr, 16)
    if not (1 <= k < bu.N):
        raise ValueError("hex fora do intervalo secp256k1")
    return bu.wif_from_priv(k, True), bu.wif_from_priv(k, False)


def wif_pair(wif):
    """A partir de um WIF qualquer devolve o par (wif_c, wif_u) da mesma chave."""
    k, _comp = bu.wif_decode(wif)
    return bu.wif_from_priv(k, True), bu.wif_from_priv(k, False)
