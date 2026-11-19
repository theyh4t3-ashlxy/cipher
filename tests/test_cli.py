import sys
import os
import unittest
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))
import cli

class TestCLI(unittest.TestCase):
    def test_parser_defaults(self):
        parser = cli.build_parser()
        args = parser.parse_args([])
        self.assertEqual(args.type, "password")
        self.assertEqual(args.len, 20)
        self.assertEqual(args.count, 1)

    def test_run_cli_output(self):
        parser = cli.build_parser()
        args = parser.parse_args(["-t", "pin", "-l", "6", "-n", "3"])
        ret = cli.run_cli(args)
        self.assertEqual(ret, 0)

if __name__ == "__main__":
    unittest.main()
