#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Utilitarios Bitcoin sem dependencias externas (stdlib apenas).

- Base58 / Base58Check
- secp256k1 (multiplicacao de ponto pura em Python)
- RIPEMD-160 puro em Python (o OpenSSL 3 do Windows/Linux nao expoe mais)
- WIF -> pubkey comprimida -> endereco P2PKH
- scripthash no formato do protocolo Electrum
"""
import hashlib

P = 0xFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFEFFFFFC2F
N = 0xFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFEBAAEDCE6AF48A03BBFD25E8CD0364141
GX = 0x79BE667EF9DCBBAC55A06295CE870B07029BFCDB2DCE28D959F2815B16F81798
GY = 0x483ADA7726A3C4655DA4FBFC0E1108A8FD17B448A68554199C47D08FFB10D4B8


def _jdouble(p):
    X, Y, Z = p
    if Y == 0:
        return (0, 1, 0)
    S = (4 * X * Y * Y) % P
    M = (3 * X * X) % P
    X3 = (M * M - 2 * S) % P
    Y3 = (M * (S - X3) - 8 * pow(Y, 4, P)) % P
    Z3 = (2 * Y * Z) % P
    return (X3, Y3, Z3)


def _jadd(p, q):
    X1, Y1, Z1 = p
    X2, Y2, Z2 = q
    if Z1 == 0:
        return q
    if Z2 == 0:
        return p
    Z1Z1 = Z1 * Z1 % P
    Z2Z2 = Z2 * Z2 % P
    U1 = X1 * Z2Z2 % P
    U2 = X2 * Z1Z1 % P
    S1 = Y1 * Z2 * Z2Z2 % P
    S2 = Y2 * Z1 * Z1Z1 % P
    if U1 == U2:
        if S1 != S2:
            return (0, 1, 0)
        return _jdouble(p)
    H = (U2 - U1) % P
    R = (S2 - S1) % P
    HH = H * H % P
    HHH = H * HH % P
    V = U1 * HH % P
    X3 = (R * R - HHH - 2 * V) % P
    Y3 = (R * (V - X3) - S1 * HHH) % P
    Z3 = (H * Z1 * Z2) % P
    return (X3, Y3, Z3)


# tabela de pontos para acelerar (4 bits por janela)
def _precomp():
    tbl = []
    base = (GX, GY, 1)
    for _ in range(64):
        row = [(0, 1, 0)]
        for _ in range(15):
            row.append(_jadd(row[-1], base))
        tbl.append(row)
        for _ in range(4):
            base = _jdouble(base)
    return tbl


_TBL = _precomp()


def pubkey_from_priv(k: int):
    """Retorna (x, y) do ponto k*G."""
    acc = (0, 1, 0)
    i = 0
    while k:
        nib = k & 15
        if nib:
            acc = _jadd(acc, _TBL[i][nib])
        k >>= 4
        i += 1
    X, Y, Z = acc
    if Z == 0:
        return (0, 0)
    zinv = pow(Z, P - 2, P)
    z2 = zinv * zinv % P
    return (X * z2 % P, Y * z2 * zinv % P)


def compressed_pubkey(k: int) -> bytes:
    x, y = pubkey_from_priv(k)
    return (b'\x02' if y % 2 == 0 else b'\x03') + x.to_bytes(32, 'big')


# ---------- RIPEMD-160 puro ----------
_RL = [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15,
       7, 4, 13, 1, 10, 6, 15, 3, 12, 0, 9, 5, 2, 14, 11, 8,
       3, 10, 14, 4, 9, 15, 8, 1, 2, 7, 0, 6, 13, 11, 5, 12,
       1, 9, 11, 10, 0, 8, 12, 4, 13, 3, 7, 15, 14, 5, 6, 2,
       4, 0, 5, 9, 7, 12, 2, 10, 14, 1, 3, 8, 11, 6, 15, 13]
_RR = [5, 14, 7, 0, 9, 2, 11, 4, 13, 6, 15, 8, 1, 10, 3, 12,
       6, 11, 3, 7, 0, 13, 5, 10, 14, 15, 8, 12, 4, 9, 1, 2,
       15, 5, 1, 3, 7, 14, 6, 9, 11, 8, 12, 2, 10, 0, 4, 13,
       8, 6, 4, 1, 3, 11, 15, 0, 5, 12, 2, 13, 9, 7, 10, 14,
       12, 15, 10, 4, 1, 5, 8, 7, 6, 2, 13, 14, 0, 3, 9, 11]
_SL = [11, 14, 15, 12, 5, 8, 7, 9, 11, 13, 14, 15, 6, 7, 9, 8,
       7, 6, 8, 13, 11, 9, 7, 15, 7, 12, 15, 9, 11, 7, 13, 12,
       11, 13, 6, 7, 14, 9, 13, 15, 14, 8, 13, 6, 5, 12, 7, 5,
       11, 12, 14, 15, 14, 15, 9, 8, 9, 14, 5, 6, 8, 6, 5, 12,
       9, 15, 5, 11, 6, 8, 13, 12, 5, 12, 13, 14, 11, 8, 5, 6]
_SR = [8, 9, 9, 11, 13, 15, 15, 5, 7, 7, 8, 11, 14, 14, 12, 6,
       9, 13, 15, 7, 12, 8, 9, 11, 7, 7, 12, 7, 6, 15, 13, 11,
       9, 7, 15, 11, 8, 6, 6, 14, 12, 13, 5, 14, 13, 13, 7, 5,
       15, 5, 8, 11, 14, 14, 6, 14, 6, 9, 12, 9, 12, 5, 15, 8,
       8, 5, 12, 9, 12, 5, 14, 6, 8, 13, 6, 5, 15, 13, 11, 11]


def _rol(x, n):
    return ((x << n) | (x >> (32 - n))) & 0xffffffff


def _f(j, x, y, z):
    if j < 16:
        return x ^ y ^ z
    if j < 32:
        return (x & y) | (~x & z)
    if j < 48:
        return (x | ~y) ^ z
    if j < 64:
        return (x & z) | (y & ~z)
    return x ^ (y | ~z)


_KL = [0x00000000, 0x5A827999, 0x6ED9EBA1, 0x8F1BBCDC, 0xA953FD4E]
_KR = [0x50A28BE6, 0x5C4DD124, 0x6D703EF3, 0x7A6D76E9, 0x00000000]


def ripemd160(msg: bytes) -> bytes:
    h0, h1, h2, h3, h4 = 0x67452301, 0xEFCDAB89, 0x98BADCFE, 0x10325476, 0xC3D2E1F0
    ml = len(msg) * 8
    msg = msg + b'\x80' + b'\x00' * ((55 - len(msg)) % 64) + ml.to_bytes(8, 'little')
    for off in range(0, len(msg), 64):
        X = [int.from_bytes(msg[off + 4 * i: off + 4 * i + 4], 'little') for i in range(16)]
        al, bl, cl, dl, el = h0, h1, h2, h3, h4
        ar, br, cr, dr, er = h0, h1, h2, h3, h4
        for j in range(80):
            t = (al + _f(j, bl, cl, dl) + X[_RL[j]] + _KL[j // 16]) & 0xffffffff
            t = (_rol(t, _SL[j]) + el) & 0xffffffff
            al, bl, cl, dl, el = el, t, bl, _rol(cl, 10), dl
            t = (ar + _f(79 - j, br, cr, dr) + X[_RR[j]] + _KR[j // 16]) & 0xffffffff
            t = (_rol(t, _SR[j]) + er) & 0xffffffff
            ar, br, cr, dr, er = er, t, br, _rol(cr, 10), dr
        t = (h1 + cl + dr) & 0xffffffff
        h1 = (h2 + dl + er) & 0xffffffff
        h2 = (h3 + el + ar) & 0xffffffff
        h3 = (h4 + al + br) & 0xffffffff
        h4 = (h0 + bl + cr) & 0xffffffff
        h0 = t
    return b''.join(x.to_bytes(4, 'little') for x in (h0, h1, h2, h3, h4))


def hash160(b: bytes) -> bytes:
    return ripemd160(hashlib.sha256(b).digest())


# ---------- Base58 ----------
B58 = '123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz'
_B58MAP = {c: i for i, c in enumerate(B58)}


def b58encode(b: bytes) -> str:
    n = int.from_bytes(b, 'big')
    s = []
    while n:
        n, r = divmod(n, 58)
        s.append(B58[r])
    pad = len(b) - len(b.lstrip(b'\x00'))
    return '1' * pad + ''.join(reversed(s))


def b58decode(s: str) -> bytes:
    n = 0
    for c in s:
        n = n * 58 + _B58MAP[c]
    b = n.to_bytes((n.bit_length() + 7) // 8, 'big') if n else b''
    pad = len(s) - len(s.lstrip('1'))
    return b'\x00' * pad + b


def b58check_encode(payload: bytes) -> str:
    chk = hashlib.sha256(hashlib.sha256(payload).digest()).digest()[:4]
    return b58encode(payload + chk)


def b58check_decode(s: str) -> bytes:
    raw = b58decode(s)
    if len(raw) < 5:
        raise ValueError('base58check curto demais')
    payload, chk = raw[:-4], raw[-4:]
    if hashlib.sha256(hashlib.sha256(payload).digest()).digest()[:4] != chk:
        raise ValueError('checksum base58check invalido')
    return payload


# ---------- WIF / enderecos ----------
def wif_decode(wif: str):
    """Retorna (privkey_int, comprimido_bool). Levanta ValueError se invalido."""
    p = b58check_decode(wif)
    if len(p) == 34 and p[0] == 0x80 and p[33] == 0x01:
        comp = True
        keyb = p[1:33]
    elif len(p) == 33 and p[0] == 0x80:
        comp = False
        keyb = p[1:33]
    else:
        raise ValueError('formato WIF inesperado')
    k = int.from_bytes(keyb, 'big')
    if not (1 <= k < N):
        raise ValueError('chave privada fora do intervalo secp256k1')
    return k, comp


def wif_to_pubkey(wif: str) -> bytes:
    k, comp = wif_decode(wif)
    pub = compressed_pubkey(k)
    if not comp:
        x, y = pubkey_from_priv(k)
        pub = b'\x04' + x.to_bytes(32, 'big') + y.to_bytes(32, 'big')
    return pub


def pubkey_to_p2pkh(pub: bytes) -> str:
    return b58check_encode(b'\x00' + hash160(pub))


def wif_to_p2pkh(wif: str) -> str:
    return pubkey_to_p2pkh(wif_to_pubkey(wif))


def wif_from_priv(k: int, compressed: bool = True) -> str:
    payload = b'\x80' + k.to_bytes(32, 'big') + (b'\x01' if compressed else b'')
    return b58check_encode(payload)


def address_to_scripthash(address: str) -> str:
    """scripthash do protocolo Electrum: sha256(scriptPubKey) invertido em bytes."""
    p = b58check_decode(address)
    if len(p) != 21 or p[0] != 0x00:
        raise ValueError('apenas P2PKH (prefixo 0x00) suportado: ' + address)
    script = b'\x76\xa9\x14' + p[1:21] + b'\x88\xac'
    return hashlib.sha256(script).digest()[::-1].hex()
