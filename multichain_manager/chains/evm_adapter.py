#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Adaptador EVM multi-provedor.

Para cada endereco EVM consultamos, por rede:
  1. RPC (varios endpoints publicos em rotacao):
       eth_getTransactionCount (nonce = numero de tx ENVIADAS),
       eth_getBalance, eth_getCode, eth_blockNumber
     O nonce prova tx de SAIDA; o saldo prova recebimento residual. Mas nao prova
     ausencia de tx recebidas e totalmente gastas -> exige-se um indexador.
  2. Indexadores de historico:
       - Blockscout API v2 (/api/v2/addresses/<a>/counters) para redes cujo
         explorador e Blockscout (lista data/evm_indexers.json), inclusive hosts
         que o proprio Electrum/Chainlist lista como EIP-3091;
       - Routescan (ethers kan v2) /v2/network/mainnet/evm/<chainId>/etherscan/api
         (txlist, tokentx, txlistinternal) para as redes cobertas;
       - Etherscan V2 quando o usuario informar api key (etherscan_api_key).

REGRA DE SEGURANCA (inegociavel):
  - status 'tx'           -> alguma fonte viu tx/nonce/saldo/codigo.
  - status 'clean'        -> RPC respondeu nonce==0, saldo==0, sem codigo E
                             ao menos um indexador respondeu 0 tx e 0 token transfers.
  - status 'inconclusive' -> qualquer erro/timeout ou ausencia de indexador.
Somente 'clean' permite exclusao (e ainda assim com todas as redes clean).
"""
import json
import os
import threading
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor

from .rpc_manager import RpcPool

_HERE = os.path.dirname(os.path.abspath(__file__))
_INDEX_FILE = os.path.join(os.path.dirname(_HERE), "data", "evm_indexers.json")

_ROUTESCAN_BASE = "https://api.routescan.io/v2/network/mainnet/evm/{cid}/etherscan/api"
_ETHERSCAN_V2 = "https://api.etherscan.io/v2/api"
# Explorador oficial da zkSync Era (API compativel com Etherscan; publica, sem chave).
_ETHERSCAN_COMPAT = {
    324: "https://block-explorer-api.mainnet.zksync.io/api",
}

_UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) multichain-manager/1.0",
       "Accept": "application/json"}

_indexers = None
_indexers_lock = threading.Lock()


def _read_indexers_json():
    """Le data/evm_indexers.json tanto de pasta quanto de dentro de um ZIP de plugin."""
    try:
        with open(_INDEX_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        pass
    try:
        this_file = __file__.replace("\\", "/")
        if ".zip/" in this_file:
            import zipfile
            archive = this_file.split(".zip/")[0] + ".zip"
            prefix = this_file.split(".zip/")[1].split("/chains/")[0]
            with zipfile.ZipFile(archive) as z:
                member = prefix + "/data/evm_indexers.json"
                return json.loads(z.read(member).decode("utf-8"))
    except Exception:
        pass
    return {"blockscout_hosts": {}, "routescan_chains": []}


def load_indexers():
    global _indexers
    with _indexers_lock:
        if _indexers is None:
            _indexers = _read_indexers_json()
        return _indexers


def _get_json(url, timeout=10):
    req = urllib.request.Request(url, headers=_UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8", "replace"))


# ---------------------------------------------------------------------------
# RPC
# ---------------------------------------------------------------------------
def query_rpc(chain, address, timeout=10):
    """Retorna dict com nonce/balance/is_contract/block; status 'ok' ou 'error'."""
    urls = chain.get("rpcs") or []
    pool = RpcPool(urls, timeout=timeout, max_urls=3)
    calls = [
        ("eth_getTransactionCount", [address, "latest"]),
        ("eth_getBalance", [address, "latest"]),
        ("eth_getCode", [address, "latest"]),
        ("eth_blockNumber", []),
    ]
    try:
        nonce, bal, code, blk = pool.batch(calls)
        return {
            "status": "ok",
            "nonce": int(nonce, 16) if isinstance(nonce, str) else int(nonce),
            "balance": int(bal, 16) if isinstance(bal, str) else int(bal),
            "is_contract": bool(code and code not in ("0x", "0x0")),
            "block": int(blk, 16) if isinstance(blk, str) else int(blk),
        }
    except Exception as e:
        return {"status": "error", "error": str(e)[:120]}


# ---------------------------------------------------------------------------
# Indexadores
# ---------------------------------------------------------------------------
def _blockscout_counters(host, address, timeout=10):
    base = host if host.startswith("http") else "https://" + host
    d = _get_json("%s/api/v2/addresses/%s/counters" % (base.rstrip("/"),
                                                        urllib.parse.quote(address)),
                  timeout=timeout)
    if "transactions_count" not in d:
        raise RuntimeError("sem transactions_count")
    return {"status": "ok",
            "tx_count": int(d.get("transactions_count") or 0),
            "token_transfers": int(d.get("token_transfers_count") or 0)}


def _routescan_ok_check(chain_id, address, timeout=10):
    """Routescan etherscan-compat: txlist + tokentx + txlistinternal (1 item)."""
    return _etherscan_compat_ok(_ROUTESCAN_BASE.format(cid=int(chain_id)), address,
                                timeout=timeout)


def _etherscan_compat_ok(base, address, timeout=10):
    """API estilo Etherscan (txlist/tokentx/txlistinternal, 1 item)."""
    q = urllib.parse.urlencode({"module": "account", "address": address,
                                "page": 1, "offset": 1})
    total = 0
    for action in ("txlist", "tokentx", "txlistinternal"):
        d = _get_json("%s?action=%s&%s" % (base, action, q), timeout=timeout)
        if d.get("status") == "1":
            res = d.get("result")
            if isinstance(res, list) and res:
                return {"status": "ok", "tx_count": 1, "token_transfers": 0}
        elif d.get("status") == "0" and d.get("message") == "No transactions found":
            continue
        elif d.get("status") == "0" and "No token transfers found" in str(d.get("message", "")):
            continue
        else:
            raise RuntimeError(str(d.get("result") or d.get("message"))[:80])
    return {"status": "ok", "tx_count": 0, "token_transfers": 0}


def _etherscan_v2(chain_id, address, api_key, timeout=10):
    q = urllib.parse.urlencode({"chainid": int(chain_id), "module": "account",
                                "address": address, "page": 1, "offset": 1,
                                "apikey": api_key})
    for action in ("txlist", "tokentx", "txlistinternal"):
        d = _get_json("%s?action=%s&%s" % (_ETHERSCAN_V2, action, q), timeout=timeout)
        if d.get("status") == "1" and d.get("result"):
            return {"status": "ok", "tx_count": 1, "token_transfers": 0}
        if d.get("status") == "0" and "No transactions found" in str(d.get("result", "")):
            continue
        if d.get("status") == "0" and "No token transfers found" in str(d.get("result", "")):
            continue
        if d.get("status") == "0" and "No internal transactions found" in str(d.get("result", "")):
            continue
        raise RuntimeError(str(d.get("result") or d.get("message"))[:80])
    return {"status": "ok", "tx_count": 0, "token_transfers": 0}


def query_indexers(chain, address, timeout=10, etherscan_api_key=None):
    """Retorna lista de (provider, resultado) usando os indexadores conhecidos da rede."""
    cid = int(chain["chainId"])
    idx = load_indexers()
    results = []
    hosts = list((idx.get("blockscout_hosts") or {}).get(str(cid)) or [])
    # Explorer EIP-3091 do proprio chainlist que seja blockscout (caso a host nao esteja na lista)
    for exp in chain.get("explorers") or []:
        h = exp.replace("https://", "").replace("http://", "").split("/")[0]
        if "blockscout" in h and h not in hosts:
            hosts.append(h)
    for h in hosts[:2]:
        try:
            r = _blockscout_counters(h, address, timeout=timeout)
            r["provider"] = "blockscout:" + h
            results.append(r)
        except Exception as e:
            results.append({"status": "error", "provider": "blockscout:" + h,
                            "error": str(e)[:100]})
    if cid in (idx.get("routescan_chains") or []):
        try:
            r = _routescan_ok_check(cid, address, timeout=timeout)
            r["provider"] = "routescan"
            results.append(r)
        except Exception as e:
            results.append({"status": "error", "provider": "routescan", "error": str(e)[:100]})
    compat = _ETHERSCAN_COMPAT.get(cid)
    if compat:
        try:
            r = _etherscan_compat_ok(compat, address, timeout=timeout)
            r["provider"] = "explorer_api"
            results.append(r)
        except Exception as e:
            results.append({"status": "error", "provider": "explorer_api", "error": str(e)[:100]})
    if etherscan_api_key:
        try:
            r = _etherscan_v2(cid, address, etherscan_api_key, timeout=timeout)
            r["provider"] = "etherscan_v2"
            results.append(r)
        except Exception as e:
            results.append({"status": "error", "provider": "etherscan_v2", "error": str(e)[:100]})
    return results


# ---------------------------------------------------------------------------
# Avaliacao combinada
# ---------------------------------------------------------------------------
def evaluate(rpc, indexer_results):
    """Combina RPC + indexadores. Retorna (status, tx_count_or_None, detail)."""
    errors = []
    if not rpc or rpc.get("status") != "ok":
        errors.append("rpc: %s" % ((rpc or {}).get("error") or "sem resposta"))
        rpc = None
    seen_tx = []
    clean_idx = []
    if rpc:
        if rpc["nonce"] > 0:
            seen_tx.append("nonce=%d" % rpc["nonce"])
        if rpc["balance"] > 0:
            seen_tx.append("saldo=%d" % rpc["balance"])
        if rpc.get("is_contract"):
            seen_tx.append("contrato")
    for r in indexer_results or []:
        if r.get("status") == "ok":
            if r.get("tx_count", 0) > 0 or r.get("token_transfers", 0) > 0:
                seen_tx.append("%s:tx=%s/tok=%s" % (r.get("provider", "?"), r.get("tx_count"),
                                                    r.get("token_transfers")))
            else:
                clean_idx.append(r.get("provider", "?"))
        else:
            errors.append("%s: %s" % (r.get("provider", "?"), r.get("error", "erro")))
    if seen_tx:
        return "tx", None, "visto: " + ", ".join(seen_tx[:5])
    if errors:
        return "inconclusive", None, "falha: " + "; ".join(errors[:4])
    if not rpc:
        return "inconclusive", None, "sem RPC"
    if not clean_idx:
        return "inconclusive", None, "sem indexador de historico para esta rede"
    if rpc["nonce"] == 0 and rpc["balance"] == 0 and not rpc.get("is_contract"):
        return "clean", 0, "rpc=0 e %s=0" % ",".join(clean_idx[:2])
    return "inconclusive", None, "estado parcial"


def query_address(chain, address, timeout=10, etherscan_api_key=None):
    """Consulta completa de UM endereco em UMA rede. Retorna dict.

    Ordem otimizada: primeiro os indexadores de historico (baratos e ja bastam
    para ver tx); se algum indexador ja enxergar transacao, o RPC nem eh chamado.
    Caso contrario o RPC eh consultado (nonce/saldo/codigo) e o resultado eh
    combinado por evaluate().
    """
    idx_timeout = max(3, min(int(timeout or 10), 8))
    idx = query_indexers(chain, address, timeout=idx_timeout, etherscan_api_key=etherscan_api_key)
    for r in idx:
        if r.get("status") == "ok" and (r.get("tx_count", 0) > 0 or r.get("token_transfers", 0) > 0):
            status, tx_count, detail = evaluate(None, idx)
            return {
                "chainId": int(chain["chainId"]), "chain": chain.get("name"),
                "address": address, "status": "tx", "tx_count": None,
                "detail": detail, "rpc": None, "indexers": idx,
            }
    rpc = query_rpc(chain, address, timeout=max(3, min(int(timeout or 10), 8)))
    status, tx_count, detail = evaluate(rpc, idx)
    return {
        "chainId": int(chain["chainId"]), "chain": chain.get("name"),
        "address": address, "status": status, "tx_count": tx_count,
        "detail": detail, "rpc": rpc, "indexers": idx,
    }


def query_many(chains, addresses, timeout=10, workers=12, etherscan_api_key=None, progress=None):
    """Consulta (chain, addr) em paralelo. addresses: lista de enderecos EVM."""
    jobs = [(c, a) for c in chains for a in addresses]
    out = []
    done = 0
    if not jobs:
        return out
    with ThreadPoolExecutor(max_workers=workers) as ex:
        futs = [ex.submit(query_address, c, a, timeout, etherscan_api_key) for c, a in jobs]
        for f in futs:
            try:
                out.append(f.result())
            except Exception as e:
                out.append({"status": "inconclusive", "detail": str(e)[:100]})
            done += 1
            if progress:
                progress(done, len(jobs))
    return out
