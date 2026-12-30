#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Relatorio de auditoria: gera texto/JSON com contagens, chaves preservadas,
elegiveis e inconclusivas, e historico de acoes (tabela audit)."""
import json
import time


class AuditManager:
    def __init__(self, store):
        self.store = store

    def summary(self):
        c = self.store.counts()
        return dict(c, generated_at=time.time())

    def report_text(self, limit=5000):
        c = self.counts = self.store.counts()
        lines = []
        lines.append("RELATORIO DE AUDITORIA — MultiChain Wallet Manager")
        lines.append("Gerado em: %s" % time.strftime("%Y-%m-%d %H:%M:%S"))
        lines.append("")
        lines.append("Chaves registradas ........: %d" % c["keys"])
        lines.append("  carregadas (100%%) ........: %d" % c["loaded"])
        lines.append("  pendentes ................: %d" % c["pending"])
        lines.append("  com erro de derivacao ....: %d" % c["errors"])
        lines.append("  com transacoes (preservar): %d" % c["with_tx"])
        lines.append("  sem transacoes (elegivel) : %d" % c["clean"])
        lines.append("  inconclusivas ............: %d" % c["inconclusive"])
        lines.append("  ainda nao verificadas ......: %d" % c["unverified"])
        lines.append("")
        lines.append("Ultimas acoes:")
        for a in self.store.audit_list(limit=100):
            lines.append("  [%s] %s %s — %s (%s)" % (
                time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(a["ts"])),
                a["action"], (a.get("priv_hex") or "")[:16], a.get("detail") or "", a.get("mode") or ""))
        return "\n".join(lines)

    def export_json(self, path):
        data = {"summary": self.summary(), "audit": self.store.audit_list(limit=2000),
                "keys": []}
        for r in self.store.loaded_keys()[:20000]:
            ph = r["priv_hex"]
            data["keys"].append({
                "priv_hex_prefix": ph[:16] + "...",
                "verdict": r.get("key_verdict"),
                "reason": r.get("verdict_reason"),
                "btc": self.store.get_btc_verdict(ph),
                "evm": self.store.evm_verdicts_for(ph),
                "trx": self.store.trx_checks_for(ph),
            })
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=1, default=str)
        return path
