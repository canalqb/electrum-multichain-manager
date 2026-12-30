#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Consulta de historico Bitcoin com MULTIPLAS fontes independentes.

Fontes (todas somente leitura, nenhuma chave privada e enviada):
  1. Servidores Electrum (protocolo 1.4) — blockchain.scripthash.get_history/listunspent.
     Consultamos mais de um servidor (consenso): soh consideramos "sem tx" quando
     TODOS os servidores respondem e concordam com zero.
     Inspirado em Beancounter / NBXplorer / BWT: indexacao por scripthash, derivacao
     de TODOS os tipos de script (p2pkh, p2pkh_u, p2wpkh, p2wpkh-p2sh, p2tr).
  2. Esplora (Blockstream e mempool.space) — /scripthash/<sha256(script) sem inverter>.
     Usa o scripthash "cru" (diferente do Electrum, que inverte os bytes).
  3. blockchain.info (fallback por endereco).

Regra de seguranca: qualquer timeout/erro/ausencia de fonte => resultado "inconclusivo"
e a carteira NUNCA pode ser excluida.
"""
import json
import socket
import ssl
import threading
import urllib.request
from concurrent.futures import ThreadPoolExecutor

# Servidores Electrum publicos (verificados em 29/12/2026). Somente leitura.
ELECTRUM_SERVERS = [
    ("electrum.blockstream.info", 50002),
    ("electrum.emzy.de", 50002),
    ("electrumx.erbium.eu", 50002),
    ("fulcrum.sethforprivacy.com", 50002),
    ("bitcoin.lukechilds.co", 50002),
    ("electrum.qtornado.com", 50002),
]
ESPLORA_BASES = [
    "https://blockstream.info/api",
    "https://mempool.space/api",
]
BLOCKCHAIN_INFO = "https://blockchain.info/rawaddr/{addr}?limit=0"


class ProviderError(Exception):
    pass


class ElectrumClient:
    """Conexao TLS persistente com pipelining JSON-RPC (protocolo Electrum 1.4)."""

    def __init__(self, host, port=50002, timeout=20):
        self.host = host
        self.port = port
        raw = socket.create_connection((host, port), timeout=timeout)
        # Electrum usa certificados self-signed; o canal continua cifrado (TLS),
        # sem validacao de CA (mesmo comportamento do proprio Electrum com SSL self-signed).
        ctx = ssl.create_default_context()
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
        try:
            self.sock = ctx.wrap_socket(raw, server_hostname=host)
        except Exception:
            raw.close()
            raise
        self.sock.settimeout(timeout)
        self.f = self.sock.makefile("rwb")
        self._id = 0
        self._call("server.version", ["multichain-manager/1.0", "1.4"])

    def _call(self, method, params):
        return self._batch([(method, params)])[0]

    def _batch(self, requests):
        ids = []
        for method, params in requests:
            self._id += 1
            ids.append(self._id)
            line = json.dumps({"id": self._id, "method": method, "params": params})
            self.f.write(line.encode() + b"\n")
        self.f.flush()
        out = {}
        for _ in ids:
            raw = self.f.readline()
            if not raw:
                raise ProviderError("servidor %s fechou a conexao" % self.host)
            try:
                r = json.loads(raw)
            except ValueError:
                continue
            out[r.get("id")] = r
        return [out.get(i) for i in ids]

    def histories(self, scripthashes):
        reqs = [("blockchain.scripthash.get_history", [sh]) for sh in scripthashes]
        return self._batch(reqs)

    def close(self):
        try:
            self.f.close()
        except Exception:
            pass
        try:
            self.sock.close()
        except Exception:
            pass


def _electrum_query_one(args):
    host, port, scripthashes = args
    """Retorna dict sh -> {'status':'ok'|'error', 'tx_count', 'last_height', 'txs', 'error'}."""
    res = {}
    try:
        c = ElectrumClient(host, port)
    except Exception as e:
        for sh in scripthashes:
            res[sh] = {"status": "error", "error": "conexao: %s" % str(e)[:80]}
        return host, res
    try:
        replies = c.histories(scripthashes)
        for sh, r in zip(scripthashes, replies):
            if not isinstance(r, dict) or r.get("error") or not isinstance(r.get("result"), list):
                err = ""
                if isinstance(r, dict):
                    err = str(r.get("error") or "resposta invalida")[:80]
                res[sh] = {"status": "error", "error": err}
                continue
            hist = r["result"]
            heights = [h.get("height", 0) for h in hist if isinstance(h, dict)]
            res[sh] = {
                "status": "ok",
                "tx_count": len(hist),
                "last_height": max(heights) if heights else 0,
                "txs": [h.get("tx_hash") for h in hist if isinstance(h, dict)][:20],
            }
    except Exception as e:
        for sh in scripthashes:
            res.setdefault(sh, {"status": "error", "error": str(e)[:80]})
    finally:
        c.close()
    return host, res


def query_electrum_servers(scripthashes, servers=None, workers=None, progress=None):
    """Consulta todos os servidores Electrum em paralelo (uma conexao por servidor).
    Retorna dict sh -> {host: resultado}."""
    servers = servers or ELECTRUM_SERVERS
    shs = list(dict.fromkeys(scripthashes))
    merged = {sh: {} for sh in shs}
    if not shs:
        return merged
    chunks = [shs[i:i + 200] for i in range(0, len(shs), 200)]
    jobs = [(host, port, ch) for (host, port) in servers for ch in chunks]
    total = len(jobs)
    done = 0
    with ThreadPoolExecutor(max_workers=workers or min(12, max(2, len(servers)))) as ex:
        for host, res in ex.map(_electrum_query_one, jobs):
            for sh, r in res.items():
                merged.setdefault(sh, {})[host] = r
            done += 1
            if progress:
                progress(done, total)
    return merged


def _http_json(url, timeout=15):
    req = urllib.request.Request(url, headers={"User-Agent": "multichain-manager/1.0"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8", "replace"))


def esplora_scripthash(plain_sh, bases=None, timeout=15):
    """Esplora: /scripthash/<sha256(script) SEM inverter>. Retorna dict por base."""
    out = {}
    for base in (bases or ESPLORA_BASES):
        try:
            d = _http_json("%s/scripthash/%s" % (base, plain_sh), timeout=timeout)
            cs = d.get("chain_stats") or {}
            ms = d.get("mempool_stats") or {}
            tc = int(cs.get("tx_count", 0)) + int(ms.get("tx_count", 0))
            bal = (int(cs.get("funded_txo_sum", 0)) - int(cs.get("spent_txo_sum", 0))
                   + int(ms.get("funded_txo_sum", 0)) - int(ms.get("spent_txo_sum", 0)))
            out[base] = {"status": "ok", "tx_count": tc, "balance_sat": bal}
        except Exception as e:
            out[base] = {"status": "error", "error": str(e)[:80]}
    return out


def blockchain_info_address(addr, timeout=15):
    try:
        d = _http_json(BLOCKCHAIN_INFO.format(addr=addr), timeout=timeout)
        return {"status": "ok", "tx_count": int(d.get("n_tx", 0)),
                "balance_sat": int(d.get("final_balance", 0))}
    except Exception as e:
        return {"status": "error", "error": str(e)[:80]}


# --------------------------------------------------------------------------
# Consenso
# --------------------------------------------------------------------------
def classify_kind(electrum_results, esplora_results, bci_results):
    """Recebe resultados por fonte para UM tipo de script.
    Retorna (estado, detalhe) com estado em {'tx', 'clean', 'inconclusive'}."""
    seen_tx = []
    errors = []
    zero_sources = []
    for host, r in (electrum_results or {}).items():
        if r.get("status") == "ok":
            if r.get("tx_count", 0) > 0:
                seen_tx.append("%s:%d" % (host, r["tx_count"]))
            else:
                zero_sources.append(host)
        else:
            errors.append("%s: %s" % (host, r.get("error", "erro")))
    for base, r in (esplora_results or {}).items():
        if r.get("status") == "ok":
            if r.get("tx_count", 0) > 0:
                seen_tx.append("%s:%d" % (base, r["tx_count"]))
            else:
                zero_sources.append(base)
        else:
            errors.append("%s: %s" % (base, r.get("error", "erro")))
    if bci_results is not None:
        if bci_results.get("status") == "ok":
            if bci_results.get("tx_count", 0) > 0:
                seen_tx.append("blockchain.info:%d" % bci_results["tx_count"])
            else:
                zero_sources.append("blockchain.info")
        else:
            errors.append("blockchain.info: %s" % bci_results.get("error", "erro"))
    if seen_tx:
        return "tx", "tx vistas em " + ", ".join(seen_tx[:6])
    if errors:
        return "inconclusive", "falha em " + "; ".join(errors[:4])
    if not zero_sources:
        return "inconclusive", "nenhuma fonte respondeu"
    return "clean", "zero tx em " + ", ".join(zero_sources[:6])
