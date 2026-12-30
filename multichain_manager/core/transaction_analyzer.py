#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Analisador de transacoes BTC/TRX/EVM por chave.

Combina os adaptadores e grava cada resultado. A logica de decisao por chave eh:

  Para cada chave (priv_hex) com enderecos derivados:
    BTC  : cada um dos 5 tipos de script consultado em TODOS os provedores
           (6 servidores Electrum + 2 Esplora + blockchain.info como confirmacao).
           Tipo eh 'tx' se qualquer fonte viu tx; 'clean' se TODAS as fontes que
           responderam concordam zero E nao houve erro em servidor ELECTRUM;
           caso contrario 'inconclusive'.
    TRON : trx_adapter.query_address
    EVM  : para cada rede selecionada, evm_adapter.query_address
  Veredicto da chave:
    'tx'           se qualquer rede/tipo for 'tx' (preservar / registrar)
    'inconclusive' se qualquer rede/tipo for inconclusivo ou faltar consulta
    'clean'        somente se todas forem 'clean'
"""
import threading
import time

from . import btc_providers as btc
from ..chains import trx_adapter
from ..chains import evm_adapter

BTC_KINDS = ("p2pkh", "p2pkh_u", "p2wpkh", "p2wpkh_p2sh", "p2tr")


def _plain_sh(electrum_sh):
    """Converte scripthash no formato Electrum (bytes invertidos) para sha256 cru."""
    raw = bytes.fromhex(electrum_sh)
    return raw[::-1].hex()


def analyze_btc_keys(store, priv_hexes, progress=None, cancel=None, timeout=20,
                     workers=8, use_esplora=True, use_bci=False):
    """Consulta BTC para as chaves informadas (usa os scripthashes gravados).
    Grava btc_checks/btc_verdicts. Retorna dict priv_hex -> (verdict, tx_count, detail)."""
    if not priv_hexes:
        return {}
    # 1) montar todas as consultas Electrum para todos os scripthashes
    per_key = {}
    all_sh = []
    for ph in priv_hexes:
        addrs = store.btc_addresses_for(ph)
        per_key[ph] = addrs
        for kind, (addr, sh) in addrs.items():
            all_sh.append(sh)
    unique_sh = list(dict.fromkeys(all_sh))
    if progress:
        progress("btc-electrum", 0, len(unique_sh))
    electrum = btc.query_electrum_servers(unique_sh, workers=workers)
    if progress:
        progress("btc-electrum", len(unique_sh), len(unique_sh))

    # 2) Esplora (scripthash cru) por tipo, em paralelo
    esplora = {}
    bci = {}
    from concurrent.futures import ThreadPoolExecutor
    jobs = []
    for ph in priv_hexes:
        for kind, (addr, sh) in per_key[ph].items():
            jobs.append((ph, kind, addr, sh))
    def _esplora_job(job):
        ph, kind, addr, sh = job
        return ph, kind, btc.esplora_scripthash(_plain_sh(sh), timeout=timeout)
    def _bci_job(job):
        ph, kind, addr, sh = job
        return ph, kind, btc.blockchain_info_address(addr, timeout=timeout)
    with ThreadPoolExecutor(max_workers=workers) as ex:
        if use_esplora:
            for i, (ph, kind, res) in enumerate(ex.map(_esplora_job, jobs)):
                esplora[(ph, kind)] = res
                if progress and i % 10 == 0:
                    progress("btc-esplora", i + 1, len(jobs))
        if use_bci:
            for i, (ph, kind, res) in enumerate(ex.map(_bci_job, jobs)):
                bci[(ph, kind)] = res

    verdicts = {}
    for ph in priv_hexes:
        if cancel and cancel():
            break
        addrs = per_key.get(ph) or {}
        kind_states = {}
        tx_total = 0
        details = []
        for kind, (addr, sh) in addrs.items():
            er = electrum.get(sh) or {}
            # toda fonte Electrum configurada precisa ter respondido? Nao: se qualquer
            # fonte Electrum viu tx => tx. Para 'clean', exigimos >=2 servidores Electrum
            # respondendo zero E nenhuma vista tx em qualquer fonte.
            ok_electrum = [h for h, r in er.items() if r.get("status") == "ok"]
            seen_tx = []
            errs = []
            for h, r in er.items():
                if r.get("status") == "ok":
                    if r.get("tx_count", 0) > 0:
                        seen_tx.append("%s:%d" % (h, r["tx_count"]))
                        tx_total += r["tx_count"]
                else:
                    errs.append("%s:%s" % (h, r.get("error", "erro")[:40]))
            es = esplora.get((ph, kind)) or {}
            for base, r in es.items():
                if r.get("status") == "ok":
                    if r.get("tx_count", 0) > 0:
                        seen_tx.append("%s:%d" % (base, r["tx_count"]))
                else:
                    errs.append("%s:%s" % (base, r.get("error", "erro")[:40]))
            bc = bci.get((ph, kind)) or {}
            if bc.get("status") == "ok" and bc.get("tx_count", 0) > 0:
                seen_tx.append("blockchain.info:%d" % bc["tx_count"])

            if seen_tx:
                state = "tx"
                detail = "tx em " + ", ".join(seen_tx[:4])
            elif len(ok_electrum) >= 2 and all(
                    r.get("tx_count", 0) == 0 for r in er.values() if r.get("status") == "ok"):
                if use_esplora:
                    if es and all(r.get("status") == "ok" for r in es.values()):
                        state = "clean"
                        detail = "zero em %d servidores Electrum + Esplora" % len(ok_electrum)
                    else:
                        state = "inconclusive"
                        detail = "Esplora sem resposta"
                else:
                    state = "clean"
                    detail = "zero em %d servidores Electrum" % len(ok_electrum)
            else:
                state = "inconclusive"
                detail = "; ".join(errs[:3]) or "fonte insuficiente"
            kind_states[kind] = (state, detail)
            # gravar por provedor
            for h, r in er.items():
                store.save_btc_check(ph, kind, "electrum:" + h, r.get("tx_count"),
                                     r.get("balance_sat"), r.get("status", "error"),
                                     r.get("error", ""))
            for base, r in es.items():
                store.save_btc_check(ph, kind, "esplora:" + base, r.get("tx_count"),
                                     r.get("balance_sat"), r.get("status", "error"),
                                     r.get("error", ""))
            if bc:
                store.save_btc_check(ph, kind, "blockchain.info", bc.get("tx_count"),
                                     bc.get("balance_sat"), bc.get("status", "error"),
                                     bc.get("error", ""))
        states = [s for s, _ in kind_states.values()]
        if "tx" in states:
            verdict = "tx"
        elif states and all(s == "clean" for s in states):
            verdict = "clean"
        else:
            verdict = "inconclusive"
        store.save_btc_verdict(ph, verdict, tx_total, " | ".join(
            "%s=%s(%s)" % (k, v[0], v[1]) for k, v in kind_states.items()))
        verdicts[ph] = (verdict, tx_total, kind_states)
    return verdicts


def analyze_trx_keys(store, priv_hexes, progress=None, cancel=None, timeout=15, workers=4):
    """Consulta TRON de cada chave (em paralelo, limitado). Grava trx_checks."""
    out = {}
    jobs = []
    for ph in priv_hexes:
        row = store.get_key(ph)
        if not row or not row.get("trx_address"):
            out[ph] = ("inconclusive", None, {}, ["sem endereco TRX"])
            continue
        jobs.append((ph, row["trx_address"]))
    from concurrent.futures import ThreadPoolExecutor, as_completed
    if not jobs:
        return out

    def _one(item):
        ph, addr = item
        try:
            return ph, trx_adapter.query_address(addr, timeout=timeout)
        except Exception as e:
            return ph, {"status": "inconclusive", "tx_total": None, "trc20_total": None,
                        "balance_sun": None, "sources": {}, "errors": [str(e)[:100]]}

    done = 0
    with ThreadPoolExecutor(max_workers=workers) as ex:
        futs = [ex.submit(_one, j) for j in jobs]
        for fut in as_completed(futs):
            ph, res = fut.result()
            for provider, s in (res.get("sources") or {}).items():
                if provider == "tronscan":
                    store.save_trx_check(ph, "tronscan", s.get("tx_total", 0),
                                         s.get("trc20_total", 0), None, "ok", "")
                elif provider == "trongrid":
                    store.save_trx_check(ph, "trongrid", 1 if s.get("tx_present") else 0,
                                         1 if s.get("trc20_present") else 0,
                                         s.get("balance_sun"), "ok", "")
            for err in res.get("errors") or []:
                # erros do TronGrid (rate-limit) sao confirmacao opcional: nao bloqueiam
                # quando o Tronscan respondeu. Erros do Tronscan bloqueiam.
                if str(err).startswith("trongrid"):
                    store.save_trx_check(ph, "trongrid_error", None, None, None, "error", err)
                else:
                    store.save_trx_check(ph, "error", None, None, None, "error", err)
            out[ph] = (res["status"], res.get("tx_total"), res.get("sources"), res.get("errors"))
            done += 1
            if progress:
                progress("trx", done, len(jobs))
            if cancel and cancel():
                break
    return out


def analyze_evm_keys(store, priv_hexes, chains, progress=None, cancel=None, timeout=10,
                     workers=10, etherscan_api_key=None):
    """Consulta EVM de cada chave nas redes selecionadas. Grava evm_checks/evm_verdicts."""
    out = {}
    jobs = []
    for ph in priv_hexes:
        row = store.get_key(ph)
        if not row or not row.get("eth_address"):
            out[ph] = {}
            continue
        for c in chains:
            jobs.append((ph, row["eth_address"], c))
    from concurrent.futures import ThreadPoolExecutor, as_completed
    done = 0
    with ThreadPoolExecutor(max_workers=workers) as ex:
        futs = {ex.submit(evm_adapter.query_address, c, addr, timeout=timeout, etherscan_api_key=etherscan_api_key): (ph, c)
                for ph, addr, c in jobs}
        for fut in as_completed(futs):
            ph, c = futs[fut]
            try:
                r = fut.result()
            except Exception as e:
                r = {"chainId": c["chainId"], "chain": c.get("name"), "status": "inconclusive",
                     "detail": str(e)[:100], "rpc": None, "indexers": []}
            cid = int(r["chainId"])
            rpc = r.get("rpc") or {}
            store.save_evm_check(ph, cid, "rpc", rpc.get("status", "error"),
                                 None, rpc.get("nonce"), rpc.get("balance"),
                                 rpc.get("error", ""))
            for ix in r.get("indexers") or []:
                store.save_evm_check(ph, cid, ix.get("provider", "idx"), ix.get("status"),
                                     ix.get("tx_count"), None, None, ix.get("error", ""))
            store.save_evm_verdict(ph, cid, r["status"], r.get("detail", ""))
            out.setdefault(ph, {})[cid] = r
            done += 1
            if progress:
                progress("evm", done, len(jobs))
            if cancel and cancel():
                break
    return out


def key_verdict(btc_verdict, trx_verdict_res, evm_verdicts, chains_expected,
                require_trx=True, require_evm=True):
    """Decisao final CONSERVADORA de uma chave.
    Retorna (verdict, reason): verdict in {'tx','clean','inconclusive'}."""
    reasons = []
    has_tx = False
    inc = False
    # BTC
    if btc_verdict is None:
        inc = True; reasons.append("BTC nao consultado")
    else:
        st = btc_verdict[0] if isinstance(btc_verdict, tuple) else btc_verdict
        if st == "tx": has_tx = True
        elif st != "clean": inc = True; reasons.append("BTC inconclusivo")
    # TRX
    if require_trx:
        if trx_verdict_res is None:
            inc = True; reasons.append("TRX nao consultado")
        else:
            st = trx_verdict_res[0] if isinstance(trx_verdict_res, tuple) else trx_verdict_res
            if st == "tx": has_tx = True
            elif st != "clean": inc = True; reasons.append("TRX inconclusivo")
    # EVM
    if require_evm:
        if not chains_expected:
            inc = True; reasons.append("sem redes EVM selecionadas")
        else:
            got = evm_verdicts or {}
            for cid in chains_expected:
                r = got.get(cid)
                if not r:
                    inc = True; reasons.append("rede %s nao consultada" % cid); continue
                st = r.get("status") if isinstance(r, dict) else r
                if st == "tx": has_tx = True
                elif st != "clean": inc = True; reasons.append("rede %s inconclusiva" % cid)
    if has_tx:
        return "tx", "transacao encontrada (preservar)"
    if inc:
        return "inconclusive", "; ".join(reasons[:6])
    return "clean", "todas as redes/tipos consultados: 0 tx"
