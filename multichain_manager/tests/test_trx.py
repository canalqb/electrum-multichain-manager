import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.dirname(ROOT))

from multichain_manager.core import keys  # noqa: E402


class TestTrxDerivation(unittest.TestCase):
    def test_key_one_trx_address(self):
        # chave privada 1 -> endereco Tron conhecido (mesmo do plugin tronwif)
        d = keys.derive_all("0" * 63 + "1")
        self.assertEqual(d["trx_address"], "TMVQGm1qAQYVdetCeGRRkTWYYrLXuHK2HC")
        self.assertEqual(d["eth_address"], "0x7e5f4552091a69125d5dfcb7b8c2659029395bdf")

    def test_parse_key_variants(self):
        wif = "KwDiBf89QgGbjEhKnhXJuH7LrciVrZi3qYjgd9M7rFU73sVHnoWn"
        for text in (wif, "p2wpkh:" + wif, "0x" + "0" * 63 + "1", "1"):
            ph, _src = keys.parse_key(text)
            self.assertEqual(ph, "0" * 63 + "1")


if __name__ == "__main__":
    unittest.main()
