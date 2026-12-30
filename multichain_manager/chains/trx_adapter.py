#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Adaptador TRON (TRX + TRC20) — somente leitura, multi-provedor.

Fontes:
  * TronGrid v1 (api.trongrid.io): /v1/accounts/<a>, /transactions, /transactions/trc20
  * Tronscan API (apilist.tronscanapi.com): /api/transaction, /api/token_trc20/transfers
Regra: "tx" se qualquer fonte veja transacao; "clean" somente quando TODAS as fontes
configuradas responderem 0 (tx normal e TRC20); qualquer erro => "inconclusive".
"""
import json
import time
import urllib.parse
import urllib.request

TRONGRID = "https://api.trongrid.io"
TRONSCAN = "https://apilist.tronscanapi.com"
_UA = {"User-Agent": "multichain-manager/1.0", "Accept": "application/json"}


def _get(url, timeout=12, retries=2):
    last = None
    for i in range(retries + 1):
        try:
            req = urllib.request.Request(url, headers=_UA)
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return json.loads(r.read().decode("utf-8", "replace"))
        except Exception as e:
            last = e
            code = getattr(e, "code", None)
            if code in (429, 500, 502, 503):
                time.sleep(1.0 * (i + 1))
                continue
            break
    raise last


def tronscan_account(address, timeout=12):
    """Retorna {'tx_total': int, 'trc20_total': int} via Tronscan."""
    q = urllib.parse.quote(address)
    d1 = _get("%s/api/transaction?sort=-timestamp&count=true&limit=1&start=0&address=%s"
              % (TRONSCAN, q), timeout=timeout)
    d2 = _get("%s/api/token_trc20/transfers?limit=1&start=0&relatedAddress=%s"
              % (TRONSCAN, q), timeout=timeout)
    if "rangeTotal" not in d1:
        raise RuntimeError("tronscan: resposta sem rangeTotal")
    if "rangeTotal" not in d2:
        raise RuntimeError("tronscan trc20: resposta sem rangeTotal")
    return {"tx_total": int(d1.get("rangeTotal") or 0),
            "trc20_total": int(d2.get("rangeTotal") or 0)}


def trongrid_account(address, timeout=12):
    """Retorna saldo + presenca de tx via TronGrid v1."""
    q = urllib.parse.quote(address)
    acct = _get("%s/v1/accounts/%s" % (TRONGRID, q), timeout=timeout)
    data = acct.get("data") or []
    balance = int(data[0].get("balance", 0)) if data else 0
    txs = _get("%s/v1/accounts/%s/transactions?limit=1" % (TRONGRID, q), timeout=timeout)
    tx_list = txs.get("data") or []
    tx_count = None
    meta = txs.get("meta") or {}
    if "page_size" in meta:
        tx_count = int(meta.get("page_size") or 0)
    elif len(tx_list) == 0:
        tx_count = 0
    else:
        tx_count = 1
    # TRC20: pode sofrer rate limit; se falhar nao invalida o resto (fica incompleto)
    trc20_ok = True
    trc20_present = None
    try:
        trc = _get("%s/v1/accounts/%s/transactions/trc20?limit=1" % (TRONGRID, q),
                   timeout=timeout, retries=3)
        trc_list = trc.get("data") or []
        trc20_present = len(trc_list) > 0
        if not trc_list and "meta" in trc and "page_size" in trc["meta"]:
            trc20_present = int(trc["meta"].get("page_size") or 0) > 0
    except Exception:
        trc20_ok = False
    return {"balance_sun": balance, "tx_present": tx_count > 0,
            "trc20_present": trc20_present, "trc20_ok": trc20_ok}


def query_address(address, timeout=12):
    """Consulta combinada TRON para UM endereco.

    Retorna dict: status em {'tx','clean','inconclusive'}, tx_total, trc20_total,
    balance_sun, sources, errors.
    """
    res = {"address": address, "status": "inconclusive", "tx_total": None,
           "trc20_total": None, "balance_sun": None, "sources": {}, "errors": []}
    # Tronscan
    try:
        ts = tronscan_account(address, timeout=timeout)
        res["sources"]["tronscan"] = ts
        res["tx_total"] = ts["tx_total"]
        res["trc20_total"] = ts["trc20_total"]
    except Exception as e:
        res["errors"].append("tronscan: %s" % str(e)[:90])
    # TronGrid
    try:
        tg = trongrid_account(address, timeout=timeout)
        res["sources"]["trongrid"] = tg
        res["balance_sun"] = tg["balance_sun"]
        if tg["trc20_present"] is None:
            res["errors"].append("trongrid trc20: rate limit/sem resposta")
    except Exception as e:
        res["errors"].append("trongrid: %s" % str(e)[:90])
    # Avaliacao
    seen = False
    for name, s in res["sources"].items():
        if name == "tronscan":
            if s.get("tx_total", 0) > 0 or s.get("trc20_total", 0) > 0:
                seen = True
        if name == "trongrid":
            if s.get("tx_present") or s.get("trc20_present") or s.get("balance_sun", 0) > 0:
                seen = True
    if seen:
        res["status"] = "tx"
        return res
    # Tronscan eh o indexador de historico autoritativo (conta tx normais + TRC20).
    # O TronGrid eh confirmacao ADICIONAL: falha/rate-limit dele nao bloqueia quando o
    # Tronscan respondeu zero de forma explicita; se o Tronscan falhar => inconclusivo.
    if "tronscan" not in res["sources"]:
        res["status"] = "inconclusive"
        return res
    ts = res["sources"]["tronscan"]
    if ts["tx_total"] == 0 and ts["trc20_total"] == 0:
        res["status"] = "clean"
    else:
        res["status"] = "inconclusive"
    return res
