#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Painel "MultiChain Manager": contagens, redes, operacoes e protecao contra
exclusao indevida.  Somente leitura/simulacao; exclusao real soh apos confirmacao
explicita, backup e revalidacao.

Importante: TODO o trabalho pesado roda em QThread propria (Worker). A interface
nunca chama rede no thread principal.
"""
import threading
import time

from PyQt6.QtCore import QThread, QTimer, Qt, pyqtSignal
from PyQt6.QtGui import QFont
from PyQt6.QtWidgets import (QCheckBox, QDialog, QFileDialog, QGridLayout, QGroupBox,
                             QHBoxLayout, QLabel, QMessageBox, QPlainTextEdit,
                             QProgressBar, QPushButton, QTabWidget, QTextEdit,
                             QVBoxLayout, QWidget)

from ..gui.wallet_table import WalletTable
from ..gui.network_status import NetworkStatusTable
from ..gui.settings import SettingsDialog


class Worker(QThread):
    """Executa uma funcao em segundo plano e emite sinais para a UI."""
    progress = pyqtSignal(str, int, int)
    finished_ok = pyqtSignal(object)
    failed = pyqtSignal(str)

    def __init__(self, fn, parent=None):
        super().__init__(parent)
        self.fn = fn

    def run(self):
        try:
            res = self.fn(self._emit_progress)
            self.finished_ok.emit(res)
        except Exception as e:
            self.failed.emit("%s: %s" % (type(e).__name__, e))

    def _emit_progress(self, phase, done, total):
        self.progress.emit(str(phase), int(done), int(total))


class Dashboard(QWidget):
    PHASE_LABEL = {
        "start": "Iniciando...", "btc-electrum": "BTC: servidores Electrum (consenso)",
        "btc-esplora": "BTC: Esplora (Blockstream/mempool.space)", "trx": "TRON: Tronscan/TronGrid",
        "evm": "EVM: RPC + indexadores", "load": "Carregando (derivando enderecos)",
        "wallet": "Lendo carteira Electrum", "add": "Registrando chaves",
        "done": "Concluído",
    }
    MAX_WALLET_ROWS = 500
    MAX_NETWORK_ROWS = 400

    def __init__(self, main_window, plugin, service, primary=False):
        super().__init__()
        self.main_window = main_window
        self.plugin = plugin
        self.service = service
        self.wallet = getattr(main_window, "wallet", None)
        self._main_window = main_window
        self._worker = None
        self._cancel_flag = threading.Event()
        self._primary = primary
        self._auto_timer = None
        self._build()
        if primary:
            self._auto_timer = QTimer(self)
            self._auto_timer.setInterval(8000)
            self._auto_timer.timeout.connect(self._check_wallet_changes)
            self._auto_timer.start()

    def stop_auto(self):
        """Para o timer de auto-importacao e sinaliza cancelamento do worker."""
        try:
            self._cancel_flag.set()
        except Exception:
            pass
        t = getattr(self, "_auto_timer", None)
        if t is not None:
            try:
                t.stop()
            except Exception:
                pass
        et = getattr(self, "evm_tab", None)
        if et is not None:
            try:
                et.stop()
            except Exception:
                pass

    # ---------------------------------------------------------------- UI
    def _build(self):
        vbox = QVBoxLayout(self)

        # --- contadores
        counts_box = QGroupBox("Situação")
        grid = QGridLayout(counts_box)
        self.lbl_total = QLabel("0")
        self.lbl_loaded = QLabel("0")
        self.lbl_tx = QLabel("0")
        self.lbl_clean = QLabel("0")
        self.lbl_inc = QLabel("0")
        self.lbl_unverified = QLabel("0")
        self.lbl_net = QLabel("0")
        big = QFont()
        big.setPointSize(16)
        big.setBold(True)
        for w in (self.lbl_total, self.lbl_loaded, self.lbl_tx, self.lbl_clean,
                  self.lbl_inc, self.lbl_unverified):
            w.setFont(big)
        grid.addWidget(QLabel("Registradas"), 0, 0)
        grid.addWidget(self.lbl_total, 1, 0)
        grid.addWidget(QLabel("Carregadas (100%)"), 0, 1)
        grid.addWidget(self.lbl_loaded, 1, 1)
        grid.addWidget(QLabel("Com transações"), 0, 2)
        grid.addWidget(self.lbl_tx, 1, 2)
        grid.addWidget(QLabel("Sem transações"), 0, 3)
        grid.addWidget(self.lbl_clean, 1, 3)
        grid.addWidget(QLabel("Inconclusivas"), 0, 4)
        grid.addWidget(self.lbl_inc, 1, 4)
        grid.addWidget(QLabel("Não verificadas"), 0, 5)
        grid.addWidget(self.lbl_unverified, 1, 5)
        self.lbl_loadstate = QLabel("")
        grid.addWidget(self.lbl_loadstate, 2, 0, 1, 6)
        self.lbl_net = QLabel("")
        grid.addWidget(self.lbl_net, 3, 0, 1, 6)
        vbox.addWidget(counts_box)

        # --- botoes de entrada
        entry_box = QGroupBox("Chaves (WIF / hex) — converter automaticamente")
        eh = QHBoxLayout(entry_box)
        self.edit_keys = QPlainTextEdit()
        self.edit_keys.setPlaceholderText(
            "Cole um ou mais WIF (comprimido/não comprimido) ou chaves hex (64), "
            "um por linha. Cada WIF é convertido para hex e derivado em BTC (5 tipos), "
            "EVM (mesmo endereço em todas as redes) e TRX.")
        self.edit_keys.setMaximumHeight(90)
        eh.addWidget(self.edit_keys, 1)
        ev = QVBoxLayout()
        self.btn_add = QPushButton("Registrar chaves")
        self.btn_add.clicked.connect(self.on_add_keys)
        self.btn_add_wallet = QPushButton("Carregar da carteira Electrum aberta")
        self.btn_add_wallet.clicked.connect(self.on_add_wallet)
        self.btn_import_csv = QPushButton("Importar CSV (coluna wif/hex)")
        self.btn_import_csv.clicked.connect(self.on_import_csv)
        ev.addWidget(self.btn_add)
        ev.addWidget(self.btn_add_wallet)
        ev.addWidget(self.btn_import_csv)
        ev.addStretch(1)
        eh.addLayout(ev)
        vbox.addWidget(entry_box)

        # --- operacoes
        ops_box = QGroupBox("Operações")
        ops_v = QVBoxLayout(ops_box)
        oh = QHBoxLayout()
        self.btn_load = QPushButton("1. Carregar tudo (derivar endereços)")
        self.btn_load.clicked.connect(self.on_load_all)
        self.btn_verify = QPushButton("2. Verificar TX (todas as redes)")
        self.btn_verify.clicked.connect(self.on_verify_all)
        self.btn_verify.setEnabled(False)
        self.btn_recheck = QPushButton("Reconsultar inconclusivos")
        self.btn_recheck.clicked.connect(self.on_recheck)
        self.btn_recheck.setEnabled(False)
        self.btn_report = QPushButton("Relatório de auditoria")
        self.btn_report.clicked.connect(self.on_report)
        self.btn_clean = QPushButton("3. Limpeza (simulação → real)")
        self.btn_clean.clicked.connect(self.on_cleanup)
        self.btn_clean.setEnabled(False)
        self.btn_cancel = QPushButton("Cancelar")
        self.btn_cancel.clicked.connect(self.on_cancel)
        self.btn_cancel.setEnabled(False)
        self.btn_settings = QPushButton("Configurações")
        self.btn_settings.clicked.connect(self.on_settings)
        for b in (self.btn_load, self.btn_verify, self.btn_recheck, self.btn_report,
                  self.btn_clean, self.btn_settings, self.btn_cancel):
            oh.addWidget(b)
        ops_v.addLayout(oh)
        self.auto_verify_check = QCheckBox("Verificar TX automaticamente após carregar 100%")
        self.auto_verify_check.setChecked(True)
        self.auto_verify_check.setToolTip(
            "Fluxo: registrar chaves → converter WIF em hex e derivar endereços BTC/EVM/TRX → "
            "carregar 100% → iniciar a verificação de transações em todas as redes.")
        oh2 = QHBoxLayout()
        oh2.addWidget(self.auto_verify_check)
        oh2.addStretch(1)
        ops_v.addLayout(oh2)
        vbox.addWidget(ops_box)

        # --- progresso
        self.progress = QProgressBar()
        self.progress.setFormat("%v/%m")
        self.progress_label = QLabel("")
        ph = QHBoxLayout()
        ph.addWidget(self.progress, 1)
        ph.addWidget(self.progress_label)
        vbox.addLayout(ph)

        # --- protecao
        self.lbl_protect = QLabel("")
        self.lbl_protect.setWordWrap(True)
        self.lbl_protect.setStyleSheet("color:#b00020; font-weight:bold;")
        vbox.addWidget(self.lbl_protect)

        # --- abas
        tabs = QTabWidget()
        self.wallet_table = WalletTable()
        tabs.addTab(self.wallet_table, "Carteiras / Chaves")
        self.network_table = NetworkStatusTable()
        tabs.addTab(self.network_table, "Redes EVM")
        from ..gui.evm_tab import EvmStatusTab
        self.evm_tab = EvmStatusTab(self.service)
        tabs.addTab(self.evm_tab, "ETH e Camadas")
        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        tabs.addTab(self.log, "Log")
        vbox.addWidget(tabs, 1)

        # refresh e feito depois pelo chamador (qt.py), dentro de try/except,
        # para que um erro de formatacao nunca derrube a criacao da aba.

    # ---------------------------------------------------------------- helpers
    def _log(self, msg):
        ts = time.strftime("%H:%M:%S")
        self.log.appendPlainText("[%s] %s" % (ts, msg))

    def _busy(self, busy):
        for b in (self.btn_add, self.btn_add_wallet, self.btn_import_csv, self.btn_load,
                  self.btn_verify, self.btn_recheck, self.btn_report, self.btn_clean,
                  self.btn_settings):
            b.setEnabled(not busy)
        self.btn_cancel.setEnabled(busy)
        if not busy:
            self._after_state()

    def _after_state(self):
        c = self.service.store.counts()
        fully = self.service.is_fully_loaded()
        self.btn_verify.setEnabled(fully and not (self._worker and self._worker.isRunning()))
        self.btn_recheck.setEnabled(bool(c["inconclusive"]) and fully and not (self._worker and self._worker.isRunning()))
        self.btn_clean.setEnabled(c["clean"] > 0 and not (self._worker and self._worker.isRunning()))
        if c["keys"] and not fully:
            self.lbl_protect.setText(
                ("Carregamento incompleto: %d pendente(s) e %d com erro. A verificação e a exclusão "
                 "só são liberadas quando 100%% das chaves estiverem carregadas.") % (c["pending"], c["errors"]))
        elif c["inconclusive"] and fully:
            self.lbl_protect.setText(
                "Proteção ativa: existem %d chave(s) inconclusiva(s). Nenhuma delas pode ser excluída. "
                "Só chaves 100%% sem tx em TODAS as redes são elegíveis." % c["inconclusive"])
        elif fully and c["loaded"]:
            self.lbl_protect.setText(
                "100% carregado. Verificação disponível. Exclusão só para chaves 'sem transações' em todas as redes.")
        else:
            self.lbl_protect.setText("Registre chaves (WIF/hex) para começar. Nada é excluído sem 100% de certeza.")

    def refresh(self):
        c = self.service.store.counts()
        self.lbl_total.setText(str(c["keys"]))
        self.lbl_loaded.setText(str(c["loaded"]))
        self.lbl_tx.setText(str(c["with_tx"]))
        self.lbl_clean.setText(str(c["clean"]))
        self.lbl_inc.setText(str(c["inconclusive"]))
        self.lbl_unverified.setText(str(c["unverified"]))
        try:
            ids = self.service.expected_evm_ids()
            self.lbl_net.setText("Redes EVM selecionadas: %d (Chainlist). Cobertura de indexadores verificada no arquivo de dados." % len(ids))
        except Exception as e:
            ids = []
            self.lbl_net.setText("Redes EVM: %s" % e)
        self.lbl_loadstate.setText(
            "Estado do carregamento: %s" % ("100% carregado" if self.service.is_fully_loaded() else "incompleto"))
        # tabela: apenas as ultimas MAX_WALLET_ROWS chaves carregadas (evita travar a UI)
        try:
            rows = []
            for r in self.service.store.loaded_keys(limit=self.MAX_WALLET_ROWS):
                item = dict(r)
                ph = r["priv_hex"]
                addrs = self.service.store.btc_addresses_for(ph)
                item["btc_addresses"] = addrs
                item["btc"] = {k: v[0] for k, v in addrs.items()}
                item["key_verdict"] = r.get("key_verdict") or None
                rows.append(item)
            total_loaded = c["loaded"]
            self.wallet_table.set_rows(rows, total=total_loaded)
        except Exception as e:
            self._log("tabela: %s" % e)
        # redes
        try:
            if not self.service.chainlist.chains:
                self.service.ensure_chains()
            cids = ids
            names = {cid: (self.service.chainlist.get(cid) or {}).get("name", "?") for cid in cids}
            from ..chains.evm_adapter import load_indexers
            idx = load_indexers()
            bs = idx.get("blockscout_hosts") or {}
            rs = idx.get("routescan_chains") or []
            indexed = {cid: bool(bs.get(str(cid)) or cid in rs or cid == 324) for cid in cids}
            by_chain = self.service.store.evm_chain_totals()
            items = sorted(by_chain.items())
            if len(items) > self.MAX_NETWORK_ROWS:
                items = items[:self.MAX_NETWORK_ROWS]
            self.network_table.set_rows(items, names=names, indexed=indexed)
        except Exception as e:
            self._log("redes: %s" % e)
        try:
            if self.evm_tab.isVisible():
                self.evm_tab.refresh()
        except Exception:
            pass
        self._after_state()

    # ---------------------------------------------------------------- acoes
    def _start(self, fn, on_ok, phase_title=""):
        if self._worker and self._worker.isRunning():
            QMessageBox.information(self, "MultiChain Manager", "Já existe uma operação em andamento.")
            return
        self._busy(True)
        w = Worker(fn, self._main_window)
        self._worker = w
        w.progress.connect(self._on_progress)
        w.finished_ok.connect(lambda res: self._on_done(res, on_ok))
        w.failed.connect(self._on_failed)
        w.start()

    def _on_progress(self, phase, done, total):
        if phase == "verdict":
            return
        label = self.PHASE_LABEL.get(phase, phase)
        if total:
            self.progress.setMaximum(total)
            self.progress.setValue(done)
        self.progress_label.setText("%s %s" % (label, ("%d/%d" % (done, total)) if total else ""))

    def _on_done(self, res, on_ok):
        old = self._worker
        self._worker = None
        if old is not None:
            try:
                old.wait(2000)
            except Exception:
                pass
        self._busy(False)
        self.progress_label.setText("Concluído")
        try:
            on_ok(res)
        except Exception as e:
            self._log("erro no pós-processamento: %s" % e)
        self.refresh()

    def _on_failed(self, msg):
        self._busy(False)
        self._log("FALHA: " + msg)
        QMessageBox.warning(self, "MultiChain Manager", msg)

    def on_cancel(self):
        self._cancel_flag.set()
        self._log("Cancelamento solicitado (a operação corrente para no próximo ponto seguro).")

    def on_add_keys(self):
        text = self.edit_keys.toPlainText()
        if not text.strip():
            return

        def job(progress):
            self._cancel_flag.clear()
            return self.service.add_keys(
                text=text, source="colado", origin="user",
                progress=lambda d, t: progress("add", d, t),
                cancel=self._cancel_flag.is_set)

        def ok(res):
            self._log("Registradas: %d novas, %d duplicadas, %d inválidas." % (
                res["new"], res["duplicate"], res["invalid"]))
            for e in res["errors"][:10]:
                self._log("  inválida: %s" % e)
            self._auto_pipeline()
        self._start(job, ok)

    # ---------------------------------------------------------------- carteira aberta
    def _wallet_address_snapshot(self):
        """Lista de enderecos da carteira aberta (rapido, apenas memoria)."""
        w = self.wallet
        if not w:
            return None
        try:
            addrs = list(w.get_addresses())
        except Exception:
            return None
        addrs.sort()
        return addrs

    def _wallet_needs_password(self):
        try:
            return bool(self.wallet and self.wallet.has_password())
        except Exception:
            return False

    def _wallet_can_export(self):
        try:
            return bool(self.wallet and self.wallet.can_export())
        except Exception:
            return False

    def on_add_wallet(self, force=False, auto=False):
        """Exporta e registra (em segundo plano) as chaves da carteira Electrum aberta.
        force=True tambem reconsulta chaves ja registradas (ex.: apos desbloquear).
        auto=True: chamada automatica (sem janelas de aviso)."""
        if auto and self._worker and self._worker.isRunning():
            return
        if not self.wallet:
            if not auto:
                QMessageBox.information(self, "MultiChain Manager", "Nenhuma carteira aberta.")
            return
        if not self._wallet_can_export():
            if not auto:
                QMessageBox.warning(self, "MultiChain Manager",
                                    "Esta carteira não permite exportar chaves privadas.")
            return
        password = None
        if self._wallet_needs_password():
            password = getattr(self.plugin, "_session_password", None)
            if password is None:
                from electrum.gui.qt.password_dialog import PasswordDialog
                d = PasswordDialog(self.main_window, "Senha da carteira para exportar WIF")
                password = d.run()
                if password is None:
                    return
                try:
                    self.plugin._session_password = password
                except Exception:
                    pass
        key = getattr(self.wallet, "basename", None) or "wallet"
        addrs = self._wallet_address_snapshot()
        if addrs is None:
            return
        try:
            self.plugin._auto_wallet_key = (key, int(self.service.store.counts()["keys"]))
            self.plugin._auto_wallet_count = len(addrs)
        except Exception:
            pass
        self._run_wallet_import(key, addrs, password, self.wallet, force=force)

    def _run_wallet_import(self, key, addrs, password, wallet_obj, force=False):
        snapshot = list(addrs)

        def job(progress):
            self._cancel_flag.clear()
            wifs = []
            seen = set()
            total = len(snapshot) or 1
            for i, a in enumerate(snapshot):
                if self._cancel_flag.is_set():
                    break
                try:
                    wif = wallet_obj.export_private_key(a, password)
                except Exception:
                    wif = None
                if wif and wif not in seen:
                    seen.add(wif)
                    wifs.append(wif)
                if i % 200 == 0 or i + 1 == total:
                    progress("wallet", i + 1, total)
            res = self.service.add_keys(
                wifs=wifs,
                source="electrum:%s" % key,
                origin="electrum",
                progress=lambda d, t: progress("add", d, t),
                cancel=self._cancel_flag.is_set)
            res["exported"] = len(wifs)
            res["addresses"] = len(snapshot)
            return res

        def ok(res):
            self._log("Carteira aberta (%s): %d endereço(s), %d WIF(s) exportado(s); "
                      "%d nova(s), %d duplicada(s), %d inválida(s)." % (
                          key, res.get("addresses", 0), res.get("exported", 0),
                          res["new"], res["duplicate"], res["invalid"]))
            try:
                self.plugin._auto_wallet_key = (key, int(self.service.store.counts()["keys"]))
                self.plugin._auto_wallet_count = len(snapshot)
            except Exception:
                pass
            self._auto_pipeline()
        self._start(job, ok)

    def _check_wallet_changes(self):
        """Timer (somente na aba principal): detecta enderecos novos importados
        na carteira Electrum e registra automaticamente em segundo plano."""
        try:
            if not self.wallet:
                return
            if self._worker and self._worker.isRunning():
                return
            if not self._wallet_can_export():
                return
            addrs = self._wallet_address_snapshot()
            if addrs is None:
                return
            key = getattr(self.wallet, "basename", None) or "wallet"
            state = getattr(self.plugin, "_auto_wallet_key", None)
            prev_count = getattr(self.plugin, "_auto_wallet_count", None)
            if state and state[0] == key and prev_count == len(addrs):
                return
            if self._wallet_needs_password() and getattr(self.plugin, "_session_password", None) is None:
                # sem senha em memoria: nao interrompe o usuario; sera importado
                # na proxima abertura/desbloqueio da carteira.
                return
            if state != (key, int(self.service.store.counts()["keys"])):
                self._log("Novos endereços detectados na carteira aberta: importando em segundo plano...")
                self.on_add_wallet()
        except Exception as e:
            try:
                self._log("auto: %s" % e)
            except Exception:
                pass

    def on_import_csv(self):
        fn, _ = QFileDialog.getOpenFileName(self, "Importar CSV", "", "CSV (*.csv *.txt);;Todos (*)")
        if not fn:
            return

        def job(progress):
            self._cancel_flag.clear()
            import csv
            keys = []
            with open(fn, "r", encoding="utf-8", errors="replace") as f:
                sample = f.read(4096)
                f.seek(0)
                delim = ";" if sample.count(";") >= sample.count(",") else ","
                rd = csv.reader(f, delimiter=delim)
                header = next(rd, None)
                cols = None
                if header:
                    low = [h.strip().lower() for h in header]
                    for cand in ("wif", "wif_compressed", "wif_uncompressed", "private_hex", "hex", "private_key", "key"):
                        if cand in low:
                            cols = [low.index(cand)]
                            break
                    # tenta varias colunas wif
                    cols = [i for i, h in enumerate(low) if "wif" in h or "hex" in h or h in ("key", "private_key")] or cols
                for row in rd:
                    if cols:
                        for i in cols:
                            if i < len(row) and row[i].strip():
                                keys.append(row[i].strip())
                    else:
                        for cell in row:
                            if cell.strip():
                                keys.append(cell.strip())
            return self.service.add_keys(
                text="\n".join(keys), source="csv:%s" % fn, origin="file",
                progress=lambda d, t: progress("add", d, t),
                cancel=self._cancel_flag.is_set)

        def ok(res):
            self._log("CSV (%s): %d nova(s), %d duplicada(s), %d inválida(s)." % (
                fn, res["new"], res["duplicate"], res["invalid"]))
            self._auto_pipeline()
        self._start(job, ok)

    def _auto_pipeline(self):
        """Fluxo pedido pelo usuario: primeiro carregar TODAS as chaves (derivar
        enderecos e converter WIF->hex), e SÓ depois, quando 100% carregado,
        iniciar a verificacao de tx em BTC/TRX/EVM."""
        if self._worker and self._worker.isRunning():
            return
        c = self.service.store.counts()
        if c["pending"] == 0:
            if (self.auto_verify_check.isChecked() and self.service.is_fully_loaded()
                    and c["unverified"] > 0):
                self.on_recheck()
            return
        def job(progress):
            self._cancel_flag.clear()
            res = self.service.load_all(
                progress=lambda d, t: progress("load", d, t),
                cancel=self._cancel_flag.is_set)
            return res
        def ok(res):
            self._log("Auto-carregamento: %d carregadas, %d erros, %d pendentes (total %d)." % (
                res["loaded"], res["errors"], res["pending"], res["total"]))
            if self.service.is_fully_loaded():
                self._log("100% carregado.")
                if self.auto_verify_check.isChecked():
                    # consults only keys without verdict or inconclusive (avoids redoing 'tx')
                    self.on_recheck()
            else:
                self._log("Carregamento incompleto (%d pendentes, %d erros): verificacao bloqueada." % (
                    res["pending"], res["errors"]))
        self._start(job, ok)

    def on_load_all(self):
        def job(progress):
            self._cancel_flag.clear()
            return self.service.load_all(
                progress=lambda d, t: progress("load", d, t),
                cancel=self._cancel_flag.is_set)
        def ok(res):
            self._log("Carregamento: %d carregadas, %d erros, %d pendentes (total %d)." % (
                res["loaded"], res["errors"], res["pending"], res["total"]))
            if self.service.is_fully_loaded():
                self._log("100% carregado — verificação liberada.")
            else:
                self._log("Carregamento incompleto — verificação bloqueada.")
        self._start(job, ok)

    def on_verify_all(self):
        if not self.service.is_fully_loaded():
            QMessageBox.warning(self, "MultiChain Manager",
                                "Carregue 100% das chaves antes de iniciar a verificação.")
            return
        def job(progress):
            self._cancel_flag.clear()
            return self.service.verify_all(
                progress=lambda phase, d, t: progress(phase, d, t),
                cancel=self._cancel_flag.is_set,
                only_uncertain=False,
                timeout=int(self.service.store.get_meta("timeout", 12)),
                use_esplora=bool(self.service.store.get_meta("use_esplora", True)),
                use_bci=bool(self.service.store.get_meta("use_bci", False)),
                etherscan_api_key=self.service.store.get_meta("etherscan_api_key", "") or None)
        def ok(res):
            self._log("Verificação concluída: %s" % res)
        self._start(job, ok)

    def on_recheck(self):
        if not self.service.is_fully_loaded():
            return
        def job(progress):
            self._cancel_flag.clear()
            return self.service.verify_all(
                progress=lambda phase, d, t: progress(phase, d, t),
                cancel=self._cancel_flag.is_set, only_uncertain=True,
                timeout=int(self.service.store.get_meta("timeout", 12)),
                use_esplora=bool(self.service.store.get_meta("use_esplora", True)),
                use_bci=bool(self.service.store.get_meta("use_bci", False)),
                etherscan_api_key=self.service.store.get_meta("etherscan_api_key", "") or None)
        self._start(job, lambda res: self._log("Reconsulta concluída: %s" % res))

    def on_report(self):
        from ..core.audit_manager import AuditManager
        txt = AuditManager(self.service.store).report_text()
        dlg = QDialog(self)
        dlg.setWindowTitle("Auditoria — MultiChain Manager")
        dlg.resize(760, 520)
        v = QVBoxLayout(dlg)
        t = QPlainTextEdit()
        t.setReadOnly(True)
        t.setPlainText(txt)
        t.setFont(QFont("monospace"))
        v.addWidget(t)
        h = QHBoxLayout()
        b1 = QPushButton("Salvar .txt")
        def save():
            fn, _ = QFileDialog.getSaveFileName(dlg, "Salvar relatório", "auditoria_multichain.txt", "*.txt")
            if fn:
                open(fn, "w", encoding="utf-8").write(txt)
                self._log("Relatório salvo em %s" % fn)
        b1.clicked.connect(save)
        b2 = QPushButton("Fechar")
        b2.clicked.connect(dlg.accept)
        h.addStretch(1); h.addWidget(b1); h.addWidget(b2)
        v.addLayout(h)
        dlg.exec()

    def on_cleanup(self):
        # 1) simulacao
        sim = self.service.cleanup_simulate()
        self._log("Simulação de limpeza: %d elegível(is), %d preservada(s) por TX, %d inconclusiva(s)." % (
            sim["clean"], sim["tx"], sim["inconclusive"]))
        if not sim["clean"]:
            QMessageBox.information(self, "MultiChain Manager",
                                    "Nenhuma chave elegível (100% sem tx em todas as redes). Nada será excluído.")
            return
        if not self.service.is_fully_loaded():
            QMessageBox.warning(self, "MultiChain Manager", "Carregamento incompleto: exclusão bloqueada.")
            return
        resp = QMessageBox.question(
            self, "Confirmar exclusão real",
            "Simulação encontrou %d chave(s) 100%% sem tx em todas as redes/tipos consultados:\n\n"
            "Serão removidas do BANCO DO PLUGIN (não da carteira Electrum), com backup JSON "
            "restaurável em ~/.multichain_manager/backups/.\n\n"
            "Deseja executar a exclusão real dessas chaves? (Cancelar = manter tudo)" % sim["clean"],
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Cancel)
        if resp != QMessageBox.StandardButton.Yes:
            self._log("Exclusão real cancelada pelo usuário.")
            return
        def confirm(clean_list):
            r = QMessageBox.question(self, "Última confirmação",
                                     "Confirmar exclusão de %d chave(s) 100%% sem tx?" % len(clean_list),
                                     QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                                     QMessageBox.StandardButton.No)
            return r == QMessageBox.StandardButton.Yes
        res = self.service.cleanup_real(confirm_callback=confirm)
        self._log("Limpeza real: removidas %d, mantidas %d, backup %s" % (
            len(res["removed"]), len(res["kept"]), res.get("backup")))
        self.refresh()

    def on_settings(self):
        dlg = SettingsDialog(self, self.service)
        if dlg.exec():
            self._log("Configurações salvas.")
            self.refresh()
