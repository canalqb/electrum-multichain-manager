#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Entrada Qt do plugin MultiChain Wallet Manager (Electrum 4.8.x)."""
from functools import partial
from typing import TYPE_CHECKING

from PyQt6.QtWidgets import QPushButton, QMessageBox

from electrum.i18n import _
from electrum.plugin import BasePlugin, hook
from electrum.gui.qt.util import WindowModalDialog, read_QIcon
from electrum.gui.common_qt.util import TaskThread

try:
    from .core.service import Service
    from .gui.dashboard import Dashboard
except Exception:  # diagnostico: grava o traceback em ~/.multichain_manager/plugin.log
    try:
        from . import _diag
        import traceback
        _diag("ERRO importando qt.py:\n" + traceback.format_exc())
    except Exception:
        pass
    raise

if TYPE_CHECKING:
    from electrum.gui.qt.main_window import ElectrumWindow


class Plugin(BasePlugin):
    """Plugin interno (pasta electrum/plugins/multichain_manager)."""

    def __init__(self, parent, config, name):
        super().__init__(parent, config, name)
        self._service = None
        self._tabs = {}
        self._dashboards = {}
        self._threads = []
        self._session_password = None
        self._auto_wallet_key = None
        self._auto_wallet_count = None
        try:
            from . import _diag
            _diag("Plugin Qt instanciado: %s" % name)
        except Exception:
            pass

    # ------------------------------------------------------------------ service
    @property
    def service(self):
        if self._service is None:
            self._service = Service()
        return self._service

    # ------------------------------------------------------------------ hooks
    @hook
    def init_menubar(self, window: 'ElectrumWindow'):
        try:
            window.wallet_menu.addAction(
                "MultiChain Manager", partial(self._show_dashboard, window))
        except Exception:
            pass

    @hook
    def load_wallet(self, wallet, window: 'ElectrumWindow'):
        """Adiciona uma aba 'MultiChain Manager' a janela do Electrum."""
        try:
            old = self._tabs.pop(id(window), None)
            if old is not None:
                try:
                    idx = window.tabs.indexOf(old)
                    if idx >= 0:
                        window.tabs.removeTab(idx)
                    old.deleteLater()
                except Exception:
                    pass
        except Exception:
            pass
        try:
            from PyQt6.QtWidgets import QWidget, QVBoxLayout
            container = QWidget()
            v = QVBoxLayout(container)
            v.setContentsMargins(0, 0, 0, 0)
            dash = Dashboard(window, self, self.service, primary=True)
            dash.wallet = wallet
            v.addWidget(dash)
            window.tabs.addTab(container, read_QIcon("tab_history.png"), _("MultiChain Manager"))
            self._tabs[id(window)] = container
            self._dashboards[id(window)] = dash
            try:
                dash.refresh()
            except Exception as re:
                try:
                    from . import _diag
                    import traceback
                    _diag("ERRO no refresh inicial: %r\n%s" % (re, traceback.format_exc()))
                except Exception:
                    pass
            # Importa automaticamente (em segundo plano) as chaves da carteira
            # Electrum aberta, como a aba "Enderecos TRX" do tronwif faz.
            try:
                from PyQt6.QtCore import QTimer
                QTimer.singleShot(1200, lambda: dash.on_add_wallet(auto=True))
            except Exception:
                pass
        except Exception as e:
            self.logger.info(f"multichain_manager: nao foi possivel criar a aba: {e!r}")
            try:
                from . import _diag
                import traceback
                _diag("ERRO ao criar aba: %r\n%s" % (e, traceback.format_exc()))
            except Exception:
                pass
            # nunca deixa a aba sumir: mostra um aviso simples com o erro
            try:
                from PyQt6.QtWidgets import QLabel, QVBoxLayout as _V
                box = QWidget()
                lay = _V(box)
                lbl = QLabel("MultiChain Manager: falha ao montar o painel: %r\n"
                             "Veja o diagnostico em %%USERPROFILE%%\\.multichain_manager\\plugin.log" % (e,))
                lbl.setWordWrap(True)
                lay.addWidget(lbl)
                window.tabs.addTab(box, read_QIcon("tab_history.png"), _("MultiChain Manager"))
                self._tabs[id(window)] = box
            except Exception:
                pass

    @hook
    def close_wallet(self, wallet, *args, **kwargs):
        self._session_password = None
        self._auto_wallet_key = None
        self._auto_wallet_count = None
        for key in list(self._tabs.keys()):
            tab = self._tabs.pop(key, None)
            dash = self._dashboards.pop(key, None)
            if dash is not None:
                try:
                    dash.stop_auto()
                except Exception:
                    pass
            if tab is not None:
                try:
                    tab.deleteLater()
                except Exception:
                    pass

    def on_close(self):
        for key in list(self._tabs.keys()):
            self._tabs.pop(key, None)
        for key in list(self._dashboards.keys()):
            dash = self._dashboards.pop(key, None)
            if dash is not None:
                try:
                    dash.stop_auto()
                except Exception:
                    pass
        self._session_password = None
        try:
            if self._service is not None:
                self._service.store.close()
        except Exception:
            pass

    # ------------------------------------------------------------------ dialog
    def _show_dashboard(self, window: 'ElectrumWindow'):
        dlg = WindowModalDialog(window, "MultiChain Manager")
        dlg.resize(1180, 760)
        from PyQt6.QtWidgets import QVBoxLayout
        v = QVBoxLayout(dlg)
        dash = Dashboard(window, self, self.service)
        dash.wallet = getattr(window, "wallet", None)
        v.addWidget(dash)
        close = QPushButton(_("Fechar"))
        close.clicked.connect(dlg.accept)
        v.addWidget(close)
        dash.refresh()
        dlg.exec()
