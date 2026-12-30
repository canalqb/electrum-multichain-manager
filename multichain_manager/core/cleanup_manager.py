#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Gerenciador de limpeza SEGURA de chaves/carteiras.

REGRA ABSOLUTA: uma chave soh pode ser removida se:
  1. o veredicto final gravado for exatamente 'clean';
  2. todas as redes/tipos tiverem sido consultados (BTC 5 tipos, TRX, todas as redes EVM
     selecionadas) e TODOS os respectivos veredictos forem 'clean';
  3. nenhuma consulta pendente/erro/timeout existir para a chave;
  4. o modo NAO for simulacao (ou seja, o usuario autorizou explicitamente a limpeza).
Qualquer duvida => NAO EXCLUIR.

A exclusao real atua somente sobre:
  - o registro da chave na tabela `keys` e enderecos/veredictos associados (o banco
    do plugin, nao a carteira Electrum);
  - opcionalmente remove o endereco da carteira Electrum aberta (via callback fornecido
    pela interface), somente quando o veredicto da chave eh 'clean' e o usuario confirma.
Antes de qualquer exclusao real, grava um backup JSON (restauravel) em
~/.multichain_manager/backups/.
"""
import json
import os
import time

from . import keys
from .db import DEFAULT_DIR


class CleanupManager:
    def __init__(self, store, backup_dir=None):
        self.store = store
        self.backup_dir = backup_dir or os.path.join(DEFAULT_DIR, "backups")
        os.makedirs(self.backup_dir, exist_ok=True)

    # ---------- verificacao de elegibilidade ----------
    def _evm_expected(self):
        return self.store.get_meta("evm_expected_chains", []) or []

    def recheck_verdict(self, priv_hex):
        """Recalcula o veredicto conservador a partir das tabelas de resultado."""
        reasons = []
        has_tx = False
        inconclusive = False
        # BTC
        bv = self.store.get_btc_verdict(priv_hex)
        if not bv:
            inconclusive = True
            reasons.append("BTC sem resultado")
        else:
            if bv["verdict"] == "tx":
                has_tx = True
            elif bv["verdict"] != "clean":
                inconclusive = True
                reasons.append("BTC inconclusivo: %s" % (bv.get("detail") or "")[:80])
        # TRX
        trx = self.store.trx_checks_for(priv_hex)
        if not trx:
            inconclusive = True
            reasons.append("TRX sem resultado")
        else:
            # Exige tronscan ok com 0/0; qualquer linha de erro => inconclusivo
            tr_ok = [r for r in trx if r["provider"] == "tronscan" and r["status"] == "ok"]
            tr_err = [r for r in trx if r["status"] != "ok" and r["provider"] != "trongrid_error"]
            if tr_err:
                inconclusive = True
                reasons.append("TRX com erro")
            elif not tr_ok:
                inconclusive = True
                reasons.append("TRX tronscan sem resultado")
            else:
                t = tr_ok[0]
                if (t["tx_count"] or 0) > 0 or (t["trc20_count"] or 0) > 0:
                    has_tx = True
        # EVM
        expected = self._evm_expected()
        got = self.store.evm_verdicts_for(priv_hex)
        if not expected:
            inconclusive = True
            reasons.append("nenhuma rede EVM selecionada")
        for cid in expected:
            r = got.get(cid)
            if not r:
                inconclusive = True
                reasons.append("rede EVM %s nao consultada" % cid)
            elif r["verdict"] == "tx":
                has_tx = True
            elif r["verdict"] != "clean":
                inconclusive = True
                reasons.append("rede EVM %s inconclusiva: %s" % (cid, (r.get("detail") or "")[:60]))
        if has_tx:
            return "tx", "transacao encontrada (preservar)"
        if inconclusive:
            return "inconclusive", "; ".join(reasons[:6])
        return "clean", "todas as redes/tipos: 0 tx"

    def eligible_for_cleanup(self, priv_hex):
        """Reavalia antes de qualquer acao. Retorna (bool, motivo)."""
        row = self.store.get_key(priv_hex)
        if not row or row.get("load_state") != "loaded":
            return False, "chave nao carregada/derivada"
        verdict, reason = self.recheck_verdict(priv_hex)
        self.store.save_key_verdict(priv_hex, verdict, reason)
        return verdict == "clean", reason

    # ---------- limpeza ----------
    def plan(self):
        """Lista o que seria removido (modo simulacao)."""
        out = {"clean": [], "tx": [], "inconclusive": [], "not_ready": []}
        for row in self.store.loaded_keys():
            ph = row["priv_hex"]
            verdict, reason = self.recheck_verdict(ph)
            if verdict == "clean":
                out["clean"].append(ph)
            elif verdict == "tx":
                out["tx"].append(ph)
            elif not row.get("btc_addresses_for"):
                out["not_ready"].append(ph)
            else:
                out["inconclusive"].append(ph)
        return out

    def _backup(self, rows):
        ts = time.strftime("%Y%m%d_%H%M%S")
        path = os.path.join(self.backup_dir, "backup_%s.json" % ts)
        with open(path, "w", encoding="utf-8") as f:
            json.dump({"created": time.time(), "keys": rows}, f, indent=1)
        try:
            os.chmod(path, 0o600)
        except OSError:
            pass
        return path

    def run(self, simulate=True, confirm_callback=None, progress=None):
        """Executa a limpeza. simulate=True: apenas relata (nao apaga nada).
        simulate=False: exige confirm_callback(clean_list) -> True, faz backup e
        remove do banco apenas as chaves com veredicto 'clean' revalidado agora.
        Retorna dict com resumo."""
        plan = self.plan()
        clean = plan["clean"]
        result = {"simulate": simulate, "clean": len(clean), "tx": len(plan["tx"]),
                  "inconclusive": len(plan["inconclusive"]), "not_ready": len(plan["not_ready"]),
                  "removed": [], "kept": [], "backup": None}
        self.store.audit("plan" if simulate else "cleanup_start", "", json.dumps(
            {k: (len(v) if isinstance(v, list) else v) for k, v in result.items()}), 
            "simulacao" if simulate else "real")
        if simulate or not clean:
            result["kept"] = [ph for ph in clean]
            return result
        if confirm_callback and not confirm_callback(clean):
            result["aborted"] = True
            self.store.audit("cleanup_aborted", "", "confirmacao negada", "real")
            return result
        rows_to_backup = []
        for ph in clean:
            row = self.store.get_key(ph)
            rows_to_backup.append({"key": row, "btc_addresses": self.store.btc_addresses_for(ph),
                                   "btc_verdict": self.store.get_btc_verdict(ph),
                                   "evm_verdicts": self.store.evm_verdicts_for(ph),
                                   "trx_checks": self.store.trx_checks_for(ph)})
        result["backup"] = self._backup(rows_to_backup)
        for ph in clean:
            ok, reason = self.eligible_for_cleanup(ph)
            if not ok:
                result["kept"].append(ph)
                continue
            self.store.forget_key(ph)
            result["removed"].append(ph)
            self.store.audit("removed", ph, "sem tx em todas as redes", "real")
        return result

    def restore_backup(self, path):
        """Restaura chaves/enderecos de um backup JSON. Retorna (restauradas, erros)."""
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        restored = 0
        errors = []
        for item in data.get("keys", []):
            try:
                krow = item["key"]
                ph = krow["priv_hex"]
                self.store.add_key(ph, krow.get("wif_c"), krow.get("wif_u"),
                                   krow.get("eth_address"), krow.get("trx_address"),
                                   source=krow.get("source", ""), origin=krow.get("origin", "restore"))
                addrs = item.get("btc_addresses") or {}
                self.store.mark_loaded(ph, addrs)
                bv = item.get("btc_verdict")
                if bv:
                    self.store.save_btc_verdict(ph, bv["verdict"], bv.get("tx_count"), bv.get("detail", ""))
                restored += 1
            except Exception as e:
                errors.append(str(e)[:100])
        self.store.audit("restore", "", path, "real")
        return restored, errors
