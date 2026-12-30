#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Aba "ETH e Camadas": mostra, para cada chave carregada, o endereco ETH/EVM
e o resultado por rede (Ethereum + principais L2s) mais o resumo das demais redes.
Somente leitura do banco do plugin. Atualiza sozinha a cada poucos segundos."""
import time

from PyQt6.QtCore import QTimer, Qt
from PyQt6.QtGui import QColor, QFont
from PyQt6.QtWidgets import (QAbstractItemView, QHBoxLayout, QLabel, QPushButton,
                             QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget)

# Redes exibidas como colunas proprias (chainId, nome curto)
MAIN_LAYERS = [
    (1, "Ethereum"),
    (42161, "Arbitrum"),
    (10, "Optimism"),
    (8453, "Base"),
    (137, "Polygon"),
    (324, "zkSync Era"),
    (59144, "Linea"),
    (534352, "Scroll"),
    (43114, "Avalanche"),
    (5000, "Mantle"),
    (100, "Gnosis"),
]

_COLORS = {
    "tx": QColor(198, 40, 40),
    "clean": QColor(46, 125, 50),
    "inconclusive": QColor(239, 108, 0),
}
_LABELS = {"tx": "COM TX", "clean": "SEM TX", "inconclusive": "INCONCL."}

MAX_ROWS = 300


class EvmStatusTab(QWidget):
    """Tabela ETH + camadas (EVM) por chave registrada."""

    def __init__(self, service, parent=None):
        super().__init__(parent)
        self.service = service
        vbox = QVBoxLayout(self)
        head = QHBoxLayout()
        self.title = QLabel("Ethereum e camadas EVM — resultados por chave/rede")
        head.addWidget(self.title, 1)
        self.btn_refresh = QPushButton("Atualizar")
        self.btn_refresh.clicked.connect(self.refresh)
        head.addWidget(self.btn_refresh)
        vbox.addLayout(head)
        self.label = QLabel("Nenhuma chave carregada ainda.")
        vbox.addWidget(self.label)
        headers = ["#", "Endereço ETH/EVM"] + [n for _cid, n in MAIN_LAYERS] + \
                  ["Outras redes (tx/sem tx/inconcl.)", "Veredicto"]
        self.table = QTableWidget(0, len(headers), self)
        self.table.setHorizontalHeaderLabels(headers)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.verticalHeader().setVisible(False)
        font = QFont("monospace")
        font.setStyleHint(QFont.StyleHint.Monospace)
        self.table.setFont(font)
        vbox.addWidget(self.table, 1)
        self._timer = QTimer(self)
        self._timer.setInterval(3000)
        self._timer.timeout.connect(self._tick)
        self._timer.start()

    def _tick(self):
        try:
            if self.isVisible():
                self.refresh()
        except Exception:
            pass

    def stop(self):
        try:
            self._timer.stop()
        except Exception:
            pass

    def refresh(self):
        store = self.service.store
        c = store.counts()
        keys = store.loaded_keys(limit=MAX_ROWS)
        main_ids = set(cid for cid, _ in MAIN_LAYERS)
        self.table.setSortingEnabled(False)
        self.table.setRowCount(len(keys))
        n_tx = n_clean = n_inc = 0
        for r, row in enumerate(keys):
            ph = row["priv_hex"]
            verdict = row.get("key_verdict") or None
            if verdict == "tx":
                n_tx += 1
            elif verdict == "clean":
                n_clean += 1
            elif verdict == "inconclusive":
                n_inc += 1
            verdicts = store.evm_verdicts_for(ph)
            vals = [str(r + 1), row.get("eth_address") or ""]
            for cid, _name in MAIN_LAYERS:
                v = verdicts.get(cid)
                vals.append(None if v is None else v.get("verdict"))
            other = {"tx": 0, "clean": 0, "inconclusive": 0}
            for cid, v in verdicts.items():
                try:
                    cid_int = int(cid)
                except Exception:
                    continue
                if cid_int in main_ids:
                    continue
                st = v.get("verdict")
                if st in other:
                    other[st] += 1
            vals.append("%d / %d / %d" % (other["tx"], other["clean"], other["inconclusive"]))
            for col, v in enumerate(vals):
                if col >= 2 and col < 2 + len(MAIN_LAYERS):
                    text = _LABELS.get(v, "—") if v is not None else "—"
                    it = QTableWidgetItem(text)
                    if v in _COLORS:
                        it.setForeground(_COLORS[v])
                    it.setData(Qt.ItemDataRole.UserRole, v or "")
                    self.table.setItem(r, col, it)
                else:
                    it = QTableWidgetItem(str(v) if v is not None else "")
                    self.table.setItem(r, col, it)
            last = len(vals)
            it = QTableWidgetItem(_LABELS.get(verdict, "não verificado"))
            if verdict in _COLORS:
                it.setForeground(_COLORS[verdict])
            self.table.setItem(r, last, it)
        self.table.resizeColumnsToContents()
        self.table.setSortingEnabled(True)
        total = c["loaded"]
        shown = "exibindo as %d mais recentes" % len(keys) if total > len(keys) else "todas"
        self.label.setText(
            "Chaves carregadas: %d (%s). Veredicto: %d com tx, %d sem tx, %d inconclusivas, "
            "%d não verificadas. Redes EVM selecionadas: %s." % (
                total, shown, c["with_tx"], c["clean"], c["inconclusive"], c["unverified"],
                self._expected_text()))
        self.title.setText("Ethereum e camadas EVM — atualizado %s" % time.strftime("%H:%M:%S"))

    def _expected_text(self):
        try:
            ids = self.service.expected_evm_ids()
            if len(ids) > len(MAIN_LAYERS):
                return "%d (Chainlist)" % len(ids)
            return ", ".join(str(i) for i in ids) or "nenhuma"
        except Exception as e:
            return "? (%s)" % e
