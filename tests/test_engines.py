import sys
import os
import unittest
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))
import crypto
import engines

class TestEngines(unittest.TestCase):
    def test_engines(self):
        state = dict(crypto.VaultManager.DEFAULTS)
        for i, func in enumerate(engines.ENGINE_FUNCS):
            res, type_name, entropy = func(state)
            self.assertIsInstance(res, str)
            self.assertTrue(len(res) > 0)
            self.assertIsInstance(type_name, str)
            self.assertTrue(len(type_name) > 0)
            self.assertIsInstance(entropy, (int, float))

if __name__ == "__main__":
    unittest.main()
