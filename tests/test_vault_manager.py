import sys
import os
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))
import unittest
import tempfile
import crypto

class TestVaultManager(unittest.TestCase):
    def test_vault(self):
        if not crypto.HAS_CRYPTO:
            self.skipTest("cryptography module not installed in current python env")
        with tempfile.TemporaryDirectory() as tmpdir:
            v_path = os.path.join(tmpdir, "test_vault.dat")
            c_path = os.path.join(tmpdir, "test_config.json")
            v = crypto.VaultManager(vault_path=v_path, config_path=c_path)
            self.assertFalse(v.is_unlocked)
            res = v.unlock("testpass123")
            self.assertTrue(res)
            self.assertTrue(v.is_unlocked)

            v.add_record("test", "testval", "Password")
            self.assertGreater(len(v.records), 0)
            self.assertTrue(any(r["val"] == "testval" for r in v.records))

            v.lock()
            self.assertFalse(v.is_unlocked)

            v2 = crypto.VaultManager(vault_path=v_path, config_path=c_path)
            res2 = v2.unlock("testpass123")
            self.assertTrue(res2)
            self.assertTrue(any(r["val"] == "testval" for r in v2.records))

            self.assertEqual(v2.clear_records(), 1)
            self.assertEqual(len(v2.records), 0)

            v3 = crypto.VaultManager(vault_path=v_path, config_path=c_path)
            self.assertTrue(v3.unlock("testpass123"))
            self.assertEqual(len(v3.records), 0)

if __name__ == "__main__":
    unittest.main()
