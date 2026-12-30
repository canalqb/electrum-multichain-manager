import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.dirname(ROOT))

from multichain_manager.core import keys  # noqa: E402
from multichain_manager.core.db import Store  # noqa: E402
from multichain_manager.core.wallet_registry import WalletRegistry  # noqa: E402


class TestRegistry(unittest.TestCase):
    def setUp(self):
        self.store = Store(":memory:")
        self.reg = WalletRegistry(self.store)

    def tearDown(self):
        self.store.close()

    def test_add_wif_converts_to_hex_and_derives(self):
        wif = "KwDiBf89QgGbjEhKnhXJuH7LrciVrZi3qYjgd9M7rFU73sVHnoWn"
        stats = self.reg.add_text_keys(wif)
        self.assertEqual(stats[0], 1)  # nova
        ph = "0" * 63 + "1"
        row = self.store.get_key(ph)
        self.assertEqual(row["wif_c"], wif)
        self.assertEqual(row["eth_address"], "0x7e5f4552091a69125d5dfcb7b8c2659029395bdf")
        self.assertEqual(row["trx_address"], "TMVQGm1qAQYVdetCeGRRkTWYYrLXuHK2HC")
        # duplicada nao entra duas vezes
        self.assertEqual(self.reg.add_text_keys(wif)[0], 0)
        # carregar (derivar enderecos)
        self.assertEqual(self.store.pending_keys()[0]["priv_hex"], ph)
        loaded, errors = self.reg.load_pending()
        self.assertEqual((loaded, errors), (1, 0))
        addrs = self.store.btc_addresses_for(ph)
        self.assertEqual(addrs["p2wpkh"][0], "bc1qw508d6qejxtdg4y5r3zarvary0c5xw7kv8f3t4")
        self.assertEqual(addrs["p2tr"][0], "bc1p0xlxvlhemja6c4dqv22uapctqupfhlxm9h8z3k2e72q4k9hcz7vqzk5jj0")

    def test_invalid_key_is_reported(self):
        stats = self.reg.add_text_keys("isto nao e uma chave")
        self.assertEqual(stats[0], 0)
        self.assertEqual(stats[2], 5)  # cada token invalido conta 1


if __name__ == "__main__":
    unittest.main()
