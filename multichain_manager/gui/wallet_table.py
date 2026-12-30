#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Tabela de chaves/enderecos com o estado de verificacao."""
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QColor, QFont
from PyQt6.QtWidgets import QAbstractItemView, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget, QLabel

_COLORS = {
    "tx": QColor(198, 40, 40),
    "clean": QColor(46, 125, 50),
    "inconclusive": QColor(239, 108, 0),
    None: QColor(120, 120, 120),
}
_LABELS = {None: "não verificado", "tx": "COM TX", "clean": "SEM TX",
           "inconclusive": "INCONCLUSIVO"}


class WalletTable(QWidget):
    """Lista as chaves registradas: enderecos ETH/TRX/BTC e veredicto final."""

    HEADERS = ["#", "Private hex (parcial)", "WIF (comprimido, parcial)", "Endereço ETH/EVM",
               "Endereço TRX", "BTC p2wpkh", "BTC p2tr", "Veredicto", "Motivo"]

    def __init__(self, parent=None):
        super().__init__(parent)
        vbox = QVBoxLayout(self)
        self.label = QLabel("Nenhuma chave registrada.")
        vbox.addWidget(self.label)
        self.table = QTableWidget(0, len(self.HEADERS), self)
        self.table.setHorizontalHeaderLabels(self.HEADERS)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSortingEnabled(True)
        self.table.verticalHeader().setVisible(False)
        font = QFont("monospace")
        font.setStyleHint(QFont.StyleHint.Monospace)
        self.table.setFont(font)
        vbox.addWidget(self.table)
        self._rows = []

    def set_rows(self, rows, total=None):
        """rows: lista de dicts com as chaves abaixo (ja limitada pela UI)."""
        self._rows = rows
        self.table.setSortingEnabled(False)
        self.table.setRowCount(len(rows))
        for r, row in enumerate(rows):
            btc = row.get("btc_addresses") or {}
            addrs = row.get("btc") or {}
            vals = [
                str(r + 1),
                (row.get("priv_hex") or "")[:20] + "…",
                (row.get("wif_c") or "")[:14] + "…",
                row.get("eth_address") or "",
                row.get("trx_address") or "",
                addrs.get("p2wpkh", ""),
                addrs.get("p2tr", ""),
            ]
            for c, v in enumerate(vals):
                it = QTableWidgetItem(str(v))
                it.setToolTip(str(v))
                self.table.setItem(r, c, it)
            verdict = row.get("key_verdict")
            it = QTableWidgetItem(_LABELS.get(verdict, str(verdict)))
            it.setForeground(_COLORS.get(verdict, QColor(0, 0, 0)))
            it.setData(Qt.ItemDataRole.UserRole, verdict or "")
            self.table.setItem(r, 7, it)
            reason = row.get("verdict_reason") or ""
            it2 = QTableWidgetItem(reason[:200])
            it2.setToolTip(reason)
            self.table.setItem(r, 8, it2)
        self.table.resizeColumnsToContents()
        self.table.setSortingEnabled(True)
        if total is None:
            total = len(rows)
        if total > len(rows):
            self.label.setText("%d chave(s) carregada(s); exibindo as %d mais recentes." % (
                total, len(rows)))
        else:
            self.label.setText("%d chave(s) registrada(s)." % len(rows))
