import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.dirname(ROOT))

from multichain_manager.core.db import Store  # noqa: E402
from multichain_manager.core.wallet_registry import WalletRegistry  # noqa: E402
from multichain_manager.core.cleanup_manager import CleanupManager  # noqa: E402

PH = "0" * 63 + "1"


class TestCleanupSafety(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.store = Store(os.path.join(self.tmp, "t.db"))
        self.reg = WalletRegistry(self.store)
        self.reg.add_text_keys("KwDiBf89QgGbjEhKnhXJuH7LrciVrZi3qYjgd9M7rFU73sVHnoWn")
        self.reg.load_pending()
        self.store.set_meta("evm_expected_chains", [1, 30])
        self.cm = CleanupManager(self.store, backup_dir=os.path.join(self.tmp, "bk"))

    def tearDown(self):
        self.store.close()

    def _make_all_clean(self):
        self.store.save_btc_verdict(PH, "clean", 0, "zero")
        self.store.save_trx_check(PH, "tronscan", 0, 0, None, "ok", "")
        for cid in (1, 30):
            self.store.save_evm_verdict(PH, cid, "clean", "rpc=0")

    def test_never_clean_if_any_network_inconclusive(self):
        self._make_all_clean()
        self.store.save_evm_verdict(PH, 30, "inconclusive", "timeout")
        ok, reason = self.cm.eligible_for_cleanup(PH)
        self.assertFalse(ok)
        self.assertIn("30", reason)

    def test_never_clean_if_network_missing(self):
        self._make_all_clean()
        self.store.set_meta("evm_expected_chains", [1, 30, 8453])
        ok, _ = self.cm.eligible_for_cleanup(PH)
        self.assertFalse(ok)

    def test_never_clean_if_btc_missing(self):
        self.store.set_meta("evm_expected_chains", [1, 30])
        self.store.save_trx_check(PH, "tronscan", 0, 0, None, "ok", "")
        for cid in (1, 30):
            self.store.save_evm_verdict(PH, cid, "clean", "rpc=0")
        ok, _ = self.cm.eligible_for_cleanup(PH)
        self.assertFalse(ok)

    def test_tx_anywhere_preserves(self):
        self._make_all_clean()
        self.store.save_trx_check(PH, "tronscan", 5, 0, None, "ok", "")
        ok, _ = self.cm.eligible_for_cleanup(PH)
        self.assertFalse(ok)

    def test_simulation_never_deletes(self):
        self._make_all_clean()
        res = self.cm.run(simulate=True)
        self.assertEqual(res["clean"], 1)
        self.assertEqual(res["removed"], [])
        self.assertIsNotNone(self.store.get_key(PH))

    def test_real_deletion_only_after_confirm_and_backup(self):
        self._make_all_clean()
        res = self.cm.run(simulate=False, confirm_callback=lambda clean: True)
        self.assertEqual(len(res["removed"]), 1)
        self.assertIsNone(self.store.get_key(PH))
        self.assertTrue(os.path.exists(res["backup"]))
        restored, errors = self.cm.restore_backup(res["backup"])
        self.assertEqual(restored, 1)
        self.assertIsNotNone(self.store.get_key(PH))

    def test_real_deletion_aborted_without_confirm(self):
        self._make_all_clean()
        res = self.cm.run(simulate=False, confirm_callback=lambda clean: False)
        self.assertEqual(res["removed"], [])
        self.assertTrue(res.get("aborted"))
        self.assertIsNotNone(self.store.get_key(PH))


if __name__ == "__main__":
    unittest.main()
