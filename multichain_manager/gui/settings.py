#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Dialogo de configuracoes do MultiChain Manager (redes EVM e chave Etherscan)."""
from PyQt6.QtWidgets import (QCheckBox, QDialog, QHBoxLayout, QLabel, QLineEdit,
                             QPlainTextEdit, QPushButton, QVBoxLayout)


class SettingsDialog(QDialog):
    def __init__(self, parent, service):
        super().__init__(parent)
        self.service = service
        self.setWindowTitle("MultiChain Manager — Configurações")
        self.setMinimumWidth(520)
        vbox = QVBoxLayout(self)

        vbox.addWidget(QLabel(
            "Redes EVM (chain IDs, separados por vírgula).\n"
            "Vazio = TODAS as redes mainnet do Chainlist (recomendado para a regra 100%).\n"
            "Sem configuração inicial: as 8 redes principais (ETH, Arbitrum, Optimism, Base,\n"
            "Polygon, zkSync, Linea, Scroll)."))
        self.ids_edit = QPlainTextEdit()
        ids_cur = service.store.get_meta("evm_chain_ids")
        if ids_cur:
            self.ids_edit.setPlainText(",".join(str(x) for x in ids_cur))
        else:
            self.ids_edit.setPlainText("")
        self.ids_edit.setPlaceholderText(
            "vazio = todas as redes do Chainlist; ou liste ex.: 1,42161,10,8453,137,324,59144,534352")
        self.ids_edit.setMaximumHeight(70)
        vbox.addWidget(self.ids_edit)

        btn_row = QHBoxLayout()
        btn_all = QPushButton("Todas as redes do Chainlist")
        btn_all.clicked.connect(lambda: self.ids_edit.setPlainText(""))
        btn_idx = QPushButton("Apenas redes com indexador de histórico")
        btn_idx.setToolTip("Redes onde é possível comprovar 'sem tx' (Blockscout/Routescan). "
                           "Redes sem indexador deixam a chave como inconclusiva.")
        def fill_indexed():
            try:
                ids = self.service.indexed_chain_ids()
                self.ids_edit.setPlainText(",".join(str(x) for x in ids))
            except Exception as e:
                self.ids_edit.setPlainText("")
        btn_idx.clicked.connect(fill_indexed)
        btn_row.addWidget(btn_all)
        btn_row.addWidget(btn_idx)
        btn_row.addStretch(1)
        vbox.addLayout(btn_row)

        row = QHBoxLayout()
        row.addWidget(QLabel("Chave API Etherscan V2 (opcional):"))
        self.etherscan_edit = QLineEdit()
        self.etherscan_edit.setText(service.store.get_meta("etherscan_api_key", "") or "")
        self.etherscan_edit.setPlaceholderText("deixe vazio para usar apenas indexadores gratuitos")
        row.addWidget(self.etherscan_edit, 1)
        vbox.addLayout(row)

        self.use_esplora = QCheckBox("Confirmar BTC também no Esplora (Blockstream + mempool.space)")
        self.use_esplora.setChecked(bool(service.store.get_meta("use_esplora", True)))
        vbox.addWidget(self.use_esplora)

        self.use_bci = QCheckBox("Confirmar BTC também no blockchain.info (mais lento; terceiro)")
        self.use_bci.setChecked(bool(service.store.get_meta("use_bci", False)))
        vbox.addWidget(self.use_bci)

        hbox = QHBoxLayout()
        hbox.addStretch(1)
        ok = QPushButton("Salvar")
        ok.clicked.connect(self._save)
        cancel = QPushButton("Cancelar")
        cancel.clicked.connect(self.reject)
        hbox.addWidget(ok)
        hbox.addWidget(cancel)
        vbox.addLayout(hbox)

    def _save(self):
        text = self.ids_edit.toPlainText().strip()
        ids = []
        if text:
            for part in text.replace(";", ",").replace("\n", ",").split(","):
                part = part.strip()
                if part.isdigit():
                    ids.append(int(part))
        self.service.store.set_meta("evm_chain_ids", ids)  # [] = todas as redes mainnet
        self.service.store.set_meta("etherscan_api_key", self.etherscan_edit.text().strip())
        self.service.store.set_meta("use_esplora", self.use_esplora.isChecked())
        self.service.store.set_meta("use_bci", self.use_bci.isChecked())
        self.accept()
