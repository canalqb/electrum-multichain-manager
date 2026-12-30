#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Testes de insercao em lote, deduplicacao e agregados por rede."""
import os
import tempfile
import unittest

from multichain_manager.core.db import Store
from multichain_manager.core.wallet_registry import WalletRegistry
from multichain_manager.core import keys


class BulkTests(unittest.TestCase):
    def setUp(self):
        fd, self.path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        self.store = Store(self.path)
        self.reg = WalletRegistry(self.store)

    def tearDown(self):
        try:
            self.store.close()
        finally:
            for suf in ("", "-wal", "-shm"):
                try:
                    os.remove(self.path + suf)
                except OSError:
                    pass

    def _wif(self, k):
        return keys.derive_all("%064x" % k)["wif_c"]

    def test_add_wif_list_bulk_and_dupes(self):
        wifs = [self._wif(1), self._wif(2), self._wif(1), "invalido"]
        new, dup, inv, errs = self.reg.add_wif_list(wifs, source="electrum:x", origin="electrum")
        self.assertEqual(new, 2)
        self.assertEqual(dup, 1)
        self.assertEqual(inv, 1)
        self.assertEqual(self.store.counts()["keys"], 2)
        # reimportar tudo => duplicado
        new, dup, inv, errs = self.reg.add_wif_list(wifs[:2], source="electrum:x", origin="electrum")
        self.assertEqual(new, 0)
        self.assertEqual(dup, 2)

    def test_load_pending_and_aggregates(self):
        self.reg.add_wif_list([self._wif(1), self._wif(2)], source="t", origin="electrum")
        loaded, errors = self.reg.load_pending()
        self.assertEqual((loaded, errors), (2, 0))
        self.assertTrue(self.store.counts()["unverified"] == 2)
        self.assertEqual(len(self.store.uncertain_priv_hexes()), 2)
        self.assertEqual(len(self.store.loaded_keys(limit=1)), 1)
        ph1 = "%064x" % 1
        self.store.save_evm_verdict(ph1, 1, "tx", "d")
        self.store.save_evm_verdict(ph1, 10, "clean", "d")
        self.store.save_evm_verdict("%064x" % 2, 1, "inconclusive", "d")
        tot = self.store.evm_chain_totals()
        self.assertEqual(tot[1], {"tx": 1, "inconclusive": 1})
        self.assertEqual(tot[10], {"clean": 1})
        # apos veredicto 'tx', chave sai dos incertos
        self.store.save_key_verdict(ph1, "tx", "r")
        self.assertNotIn(ph1, self.store.uncertain_priv_hexes())


if __name__ == "__main__":
    unittest.main()
