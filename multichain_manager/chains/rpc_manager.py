#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Cliente JSON-RPC HTTP (chamadas simples e em lote), timeout, retry e rotacao de endpoints."""
import json
import time
import urllib.request

_HEADERS = {"Content-Type": "application/json", "User-Agent": "multichain-manager/1.0"}


def rpc_call(url, method, params=None, timeout=10, retries=0):
    payload = json.dumps({"jsonrpc": "2.0", "id": 1, "method": method,
                          "params": params or []}).encode()
    last = None
    for attempt in range(retries + 1):
        try:
            req = urllib.request.Request(url, data=payload, headers=_HEADERS)
            with urllib.request.urlopen(req, timeout=timeout) as r:
                resp = json.loads(r.read())
            if isinstance(resp, dict) and resp.get("error"):
                raise RuntimeError(str(resp["error"])[:120])
            return resp.get("result")
        except Exception as e:
            last = e
            if attempt < retries:
                time.sleep(0.3)
    raise last


def rpc_batch(url, calls, timeout=10):
    """calls: [(method, params), ...] -> list of results (na mesma ordem)."""
    payload = json.dumps([{"jsonrpc": "2.0", "id": i, "method": m, "params": p}
                          for i, (m, p) in enumerate(calls)]).encode()
    req = urllib.request.Request(url, data=payload, headers=_HEADERS)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        resp = json.loads(r.read())
    if not isinstance(resp, list):
        raise RuntimeError("resposta em lote invalida")
    out = [None] * len(calls)
    for item in resp:
        idx = item.get("id")
        if isinstance(idx, int) and 0 <= idx < len(calls):
            if item.get("error"):
                out[idx] = ("__error__", str(item["error"])[:120])
            else:
                out[idx] = ("__ok__", item.get("result"))
    if any(x is None for x in out):
        raise RuntimeError("resposta incompleta")
    for kind, val in out:
        if kind == "__error__":
            raise RuntimeError(val)
    return [v for _k, v in out]


class RpcPool:
    """Tenta alguns RPCs de uma rede ate um responder.

    Limita o numero de URLs tentadas (as primeiras sao os RPCs confiaveis do
    proprio plugin) e nao repete uma URL que deu timeout — assim redes com
    endpoints mortos nao travam a verificacao.
    """

    def __init__(self, urls, timeout=10, max_urls=3):
        urls = [u for u in (urls or []) if isinstance(u, str) and u.startswith("https://")]
        self.urls = urls[:max(1, int(max_urls))]
        self.timeout = timeout

    def call(self, method, params=None, timeout=None):
        errs = []
        for u in self.urls:
            try:
                return rpc_call(u, method, params, timeout=timeout or self.timeout)
            except Exception as e:
                errs.append("%s: %s" % (u[:45], str(e)[:70]))
        raise RuntimeError("; ".join(errs) or "sem RPC")

    def batch(self, calls, timeout=None):
        errs = []
        for u in self.urls:
            try:
                return rpc_batch(u, calls, timeout=timeout or self.timeout)
            except Exception as e:
                errs.append("%s: %s" % (u[:45], str(e)[:70]))
        raise RuntimeError("; ".join(errs) or "sem RPC")
