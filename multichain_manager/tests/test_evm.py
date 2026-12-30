import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.dirname(ROOT))

from multichain_manager.chains import evm_adapter  # noqa: E402


class TestEvmEvaluation(unittest.TestCase):
    def test_tx_when_any_source_sees_tx(self):
        rpc = {"status": "ok", "nonce": 3, "balance": 0, "is_contract": False}
        status, _tc, _detail = evm_adapter.evaluate(rpc, [])
        self.assertEqual(status, "tx")

    def test_clean_requires_indexer_and_zero_everything(self):
        rpc = {"status": "ok", "nonce": 0, "balance": 0, "is_contract": False}
        idx = [{"status": "ok", "tx_count": 0, "token_transfers": 0, "provider": "x"}]
        self.assertEqual(evm_adapter.evaluate(rpc, idx)[0], "clean")

    def test_no_indexer_is_inconclusive(self):
        rpc = {"status": "ok", "nonce": 0, "balance": 0, "is_contract": False}
        self.assertEqual(evm_adapter.evaluate(rpc, [])[0], "inconclusive")

    def test_any_error_blocks_clean(self):
        rpc = {"status": "ok", "nonce": 0, "balance": 0, "is_contract": False}
        idx = [{"status": "ok", "tx_count": 0, "token_transfers": 0, "provider": "x"},
               {"status": "error", "error": "timeout", "provider": "y"}]
        self.assertEqual(evm_adapter.evaluate(rpc, idx)[0], "inconclusive")

    def test_rpc_error_blocks(self):
        idx = [{"status": "ok", "tx_count": 0, "token_transfers": 0, "provider": "x"}]
        self.assertEqual(evm_adapter.evaluate({"status": "error", "error": "down"}, idx)[0],
                         "inconclusive")

    def test_balance_seen_counts_as_tx(self):
        rpc = {"status": "ok", "nonce": 0, "balance": 5, "is_contract": False}
        self.assertEqual(evm_adapter.evaluate(rpc, [])[0], "tx")


if __name__ == "__main__":
    unittest.main()
