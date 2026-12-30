#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Tabela de status das redes EVM consultadas."""
from PyQt6.QtWidgets import QAbstractItemView, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget, QLabel


class NetworkStatusTable(QWidget):
    HEADERS = ["Chain ID", "Rede", "Com TX", "Sem TX", "Inconclusivo", "Fonte de histórico conhecida"]

    def __init__(self, parent=None):
        super().__init__(parent)
        vbox = QVBoxLayout(self)
        self.label = QLabel("Nenhuma rede consultada.")
        vbox.addWidget(self.label)
        self.table = QTableWidget(0, len(self.HEADERS), self)
        self.table.setHorizontalHeaderLabels(self.HEADERS)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.verticalHeader().setVisible(False)
        vbox.addWidget(self.table)

    def set_rows(self, rows, names=None, indexed=None):
        names = names or {}
        indexed = indexed or {}
        self.table.setRowCount(len(rows))
        for r, row in enumerate(rows):
            cid, stats = row
            vals = [str(cid), names.get(cid, "?"), str(stats.get("tx", 0)),
                    str(stats.get("clean", 0)), str(stats.get("inconclusive", 0)),
                    "sim" if indexed.get(cid) else "NÃO (será inconclusivo)"]
            for c, v in enumerate(vals):
                self.table.setItem(r, c, QTableWidgetItem(v))
        self.table.resizeColumnsToContents()
        self.label.setText("%d rede(s) EVM com resultados." % len(rows))
