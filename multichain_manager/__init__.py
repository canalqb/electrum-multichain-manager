#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""MultiChain Wallet Manager — plugin para Electrum (Qt).

Registra chaves (WIF/hex) vindas da carteira aberta ou coladas, converte WIF ->
hex, deriva enderecos BTC (5 tipos) / EVM (todas as redes do Chainlist) / TRX,
consulta transacoes em multiplas fontes e so permite exclusao quando TODAS as
consultas foram 100% sem transacao.

Este arquivo tambem instala um carregador proprio para subpacotes (core/, chains/,
gui/) quando o plugin roda como ZIP externo: o Electrum 4.8.x executa o
__init__.py com o nome de modulo cru (ex.: 'multichain_manager') mas registra o
modulo em sys.modules como 'electrum_external_plugins.multichain_manager';
os imports relativos de qt.py/core/... precisam ser resolvidos a partir do
proprio arquivo .zip.
"""
import importlib.abc
import importlib.util
import sys
import zipfile

plugin_name = "multichain_manager"


class _ZipLoader(importlib.abc.Loader):
    def __init__(self, finder, member, fullname):
        self.finder = finder
        self.member = member
        self.fullname = fullname

    def create_module(self, spec):
        return None

    def exec_module(self, module):
        code = self.finder._read_member(self.member, self.fullname)
        exec(code, module.__dict__)

    def get_filename(self, fullname=None):
        return self.finder.archive + "/" + self.member

    def get_data(self, path):
        if isinstance(path, str) and path.startswith(self.finder.archive + "/"):
            return self.finder._zip.read(path[len(self.finder.archive) + 1:])
        raise OSError(path)


class _ZipPluginFinder(importlib.abc.MetaPathFinder):
    """Resolve electrum_external_plugins.<name>.* a partir do ZIP do plugin."""

    def __init__(self, archive, prefix, root_name):
        self.archive = archive
        self.prefix = prefix.rstrip("/") + "/"
        self.root_name = root_name
        self._zip = zipfile.ZipFile(archive)
        self._members = {}
        for n in self._zip.namelist():
            if n.startswith(self.prefix) and n.endswith(".py"):
                self._members[n[len(self.prefix):]] = n

    def _read_member(self, member, fullname):
        src = self._zip.read(member)
        return compile(src, self.archive + "/" + member, "exec")

    def find_spec(self, fullname, path=None, target=None):
        if fullname == self.root_name:
            rel = ""
        elif fullname.startswith(self.root_name + "."):
            rel = fullname[len(self.root_name) + 1:].replace(".", "/")
        else:
            return None
        if rel == "":
            candidates = [("__init__.py", True)]
        else:
            candidates = [(rel + "/__init__.py", True), (rel + ".py", False)]
        for cand, is_pkg in candidates:
            member = self._members.get(cand)
            if member is None:
                continue
            spec = importlib.util.spec_from_loader(
                fullname, _ZipLoader(self, member, fullname), is_package=is_pkg)
            if is_pkg:
                spec.submodule_search_locations = [self.archive + "/" + self.prefix.rstrip("/")]
            spec.origin = self.archive + "/" + member
            return spec
        return None


def _install_zip_finder():
    """Chamado quando o plugin eh carregado de um ZIP externo."""
    try:
        this_file = __file__
    except NameError:
        return
    if ".zip/" not in this_file.replace("\\", "/"):
        return  # rodando de pasta (interno/testes): imports relativos normais
    norm = this_file.replace("\\", "/")
    archive = norm.split(".zip/")[0] + ".zip"
    prefix = norm.split(".zip/")[1].rsplit("/", 1)[0]
    root = None
    for key, mod in list(sys.modules.items()):
        if mod is None:
            continue
        f = getattr(mod, "__file__", None)
        if f and f.replace("\\", "/") == norm and key.startswith("electrum_external_plugins."):
            root = key
            break
    if root is None:
        name = __name__.split(".")[-1]
        root = "electrum_external_plugins." + name
    # o Electrum 4.8.x nao registra o pacote pai 'electrum_external_plugins';
    # sem ele, 'from ..chains import x' dentro de core/ falha.
    parent = root.split(".")[0]
    if parent not in sys.modules:
        import types
        pkg = types.ModuleType(parent)
        pkg.__path__ = []
        pkg.__package__ = parent
        sys.modules[parent] = pkg
    for f in list(sys.meta_path):
        if isinstance(f, _ZipPluginFinder) and f.archive == archive:
            return
    try:
        finder = _ZipPluginFinder(archive, prefix, root)
        sys.meta_path.insert(0, finder)
    except Exception:
        pass


def _diag(msg):
    try:
        import os as _os, time as _time
        d = _os.path.join(_os.path.expanduser("~"), ".multichain_manager")
        _os.makedirs(d, exist_ok=True)
        with open(_os.path.join(d, "plugin.log"), "a", encoding="utf-8") as f:
            f.write("[%s] %s\n" % (_time.strftime("%Y-%m-%d %H:%M:%S"), msg))
    except Exception:
        pass


_install_zip_finder()
_diag("plugin __init__ carregado (file=%s)" % globals().get("__file__", "?"))
