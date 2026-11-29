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

    def test_emoji_len_independent_from_pwd_len(self):
        state = dict(crypto.VaultManager.DEFAULTS)
        state["pwd_len"] = 32
        state["emoji_len"] = 7
        res, type_name, _ = engines.gen_emoji(state)
        self.assertEqual(type_name, "Cursed Emoji")
        self.assertEqual(len(res), 7)

if __name__ == "__main__":
    unittest.main()
