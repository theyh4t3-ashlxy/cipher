import sys
import os
import unittest
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

class TestAppInit(unittest.TestCase):
    def test_app_init(self):
        try:
            import app
        except ImportError as e:
            self.skipTest(f"GUI dependencies not installed: {e}")
        ui = app.VaultForgeUI()
        self.assertIsNotNone(ui)

if __name__ == "__main__":
    unittest.main()
