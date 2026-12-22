import tempfile
import unittest
from pathlib import Path
import fpk_lab as f


class TestFpk(unittest.TestCase):
    def test_matrix(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)/"rig"
            f.generate(root)
            for name in f.CASES:
                with self.subTest(case=name):
                    r = f.inspect(root/name)
                    expected = {"inhibited":"suppression_ok", "missing_rx_log":"missing_log"}.get(name, name)
                    self.assertEqual(r["first_finding"], expected)
                    self.assertEqual(r["status"], "PASS" if name in ("healthy", "inhibited") else
                                     "REVIEW" if name in ("gateway_missing","missing_rx_log") else "FAIL")
            (root/"healthy/app.dlt").write_bytes((root/"wrong_tx/app.dlt").read_bytes())
            with self.assertRaises(ValueError):
                f.inspect(root/"healthy")


if __name__ == "__main__":
    unittest.main()
