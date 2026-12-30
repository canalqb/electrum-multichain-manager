import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.dirname(ROOT))

from multichain_manager.core.service import Service  # noqa: E402
from multichain_manager.core.cleanup_manager import CleanupManager  # noqa: E402

WIF = "KwDiBf89QgGbjEhKnhXJuH7LrciVrZi3qYjgd9M7rFU73sVHnoWn"
PH = "0" * 63 + "1"


class TestServiceFlow(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.svc = Service(db_path=os.path.join(self.tmp, "t.db"),
                           cache_path=os.path.join(self.tmp, "cl.json"),
                           backup_dir=os.path.join(self.tmp, "bk"))

    def tearDown(self):
        self.svc.store.close()

    def test_verify_blocked_until_all_loaded(self):
        res = self.svc.add_keys(text=WIF)
        self.assertEqual(res["new"], 1)
        self.assertFalse(self.svc.is_fully_loaded())
        with self.assertRaises(RuntimeError):
            self.svc.verify_all()
        self.svc.load_all()
        self.assertTrue(self.svc.is_fully_loaded())

    def test_wif_is_converted_to_hex(self):
        self.svc.add_keys(text=WIF)
        row = self.svc.store.get_key(PH)
        self.assertIsNotNone(row)
        self.assertEqual(row["priv_hex"], PH)
        self.assertEqual(row["wif_u"][0], "5")

    def test_cleanup_requires_revalidation(self):
        self.svc.add_keys(text=WIF)
        self.svc.load_all()
        self.svc.store.set_meta("evm_expected_chains", [1])
        # resultado artificialmente "clean" sem todos os dados: revalidacao deve recusar
        self.svc.store.save_key_verdict(PH, "clean", "forjado")
        ok, _ = self.svc.cleanup.eligible_for_cleanup(PH)
        self.assertFalse(ok)


if __name__ == "__main__":
    unittest.main()
