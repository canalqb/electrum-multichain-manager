#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Inventario de carteiras Electrum locais (somente leitura).

Le os arquivos de carteira JSON do Electrum (imported), extrai os WIFs
quando estao em texto claro (sem senha) e informa quantos enderecos/chaves
existem. Nada eh modificado; arquivos criptografados sao apenas contados.
"""
import json
import os
import time


def electrum_wallet_dirs():
    """Pastas candidatas de carteira (Windows e Linux/macOS)."""
    out = []
    appdata = os.environ.get("APPDATA")
    if appdata:
        out.append(os.path.join(appdata, "Electrum", "wallets"))
    out.append(os.path.join(os.path.expanduser("~"), ".electrum", "wallets"))
    out.append(os.path.join(os.path.expanduser("~"), "Library", "Application Support", "Electrum", "wallets"))
    return [d for d in dict.fromkeys(out) if os.path.isdir(d)]


def inspect_wallet_file(path):
    """Retorna dict com tipo, #enderecos, #keypairs, #WIFs em claro, #criptografados."""
    info = {"path": path, "name": os.path.basename(path), "size": 0, "wallet_type": None,
            "addresses": 0, "keypairs": 0, "wifs_plain": [], "encrypted_keys": 0,
            "error": None}
    try:
        info["size"] = os.path.getsize(path)
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            data = json.load(f)
        info["wallet_type"] = data.get("wallet_type")
        info["addresses"] = len(data.get("addresses") or {})
        kp = (data.get("keystore") or {}).get("keypairs") or {}
        info["keypairs"] = len(kp)
        for pub, val in kp.items():
            if isinstance(val, str) and len(val) in (51, 52) and val[0] in "5KL9":
                info["wifs_plain"].append(val)
            elif isinstance(val, str) and val.startswith(("p2pkh:", "p2wpkh:")):
                info["wifs_plain"].append(val)
            else:
                info["encrypted_keys"] += 1
    except Exception as e:
        info["error"] = str(e)[:150]
    return info


def scan_wallet_dirs(dirs=None):
    """Lista todas as carteiras Electrum encontradas (sem carregar o conteudo inteiro)."""
    dirs = dirs or electrum_wallet_dirs()
    found = []
    for d in dirs:
        try:
            for name in os.listdir(d):
                p = os.path.join(d, name)
                if not os.path.isfile(p) or name.endswith((".bak", ".tmp")):
                    continue
                try:
                    with open(p, "r", encoding="utf-8", errors="replace") as f:
                        head = f.read(200)
                    if '"wallet_type"' in head or "wallet_type" in head:
                        found.append({"path": p, "name": name, "size": os.path.getsize(p)})
                except Exception:
                    continue
        except Exception:
            continue
    return found
