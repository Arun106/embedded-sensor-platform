import tempfile
import unittest
from unittest.mock import patch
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
                    r["decoded"] = f.decoded(r)
                    if name in ("wrong_display", "fpk_decode"):
                        last = r["decoded"][-1]
                        self.assertEqual((last["expected"], last["observed"]), ("LEFT", "RIGHT"))
                        with patch("triage.chat_json") as chat:
                            chat.return_value = {"choice": "A", "evidence_id": last["id"]}
                            self.assertIn(f.recommend(r, "qwen3.5:4b")["next_check"], f.CHECKS[name])
                            chat.return_value = {"choice": "Duplicate packets", "evidence_id": last["id"]}
                            with self.assertRaises(ValueError):
                                f.recommend(r, "qwen3.5:4b")
                    self.assertEqual(r["first_finding"], expected)
                    self.assertEqual(r["status"], "PASS" if name in ("healthy", "inhibited") else
                                     "REVIEW" if name in ("gateway_missing","missing_rx_log") else "FAIL")
            (root/"healthy/app.dlt").write_bytes((root/"wrong_tx/app.dlt").read_bytes())
            with self.assertRaises(ValueError):
                f.inspect(root/"healthy")


if __name__ == "__main__":
    unittest.main()
