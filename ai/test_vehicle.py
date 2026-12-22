import json
from pathlib import Path
import tempfile
import unittest
import vehicle_triage as v


class VehicleTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        v.generate(self.root)
        self.profile = json.loads(v.logs.DBC.with_name("profile.json").read_text())

    def read(self, version, other=None):
        dlt = self.root / version / "capture.dlt"
        blf = self.root / (other or version) / "capture.blf"
        return v.inspect_capture(dlt, None if version == "setup" else blf, self.profile)

    def test_regression(self):
        rows = self.read("R1.1")["evidence"]
        self.assertEqual([(r["latency_ms"], r["verdict"]) for r in rows], [(140, "FAIL")]*2)

    def test_baseline(self):
        self.assertEqual(self.read("R1.2")["evidence"][0]["latency_ms"], 40)

    def test_profile(self):
        self.assertEqual(self.read("setup")["evidence"][-1]["error_code"], "XYZ_1045")
        self.profile["errors"].clear()
        self.assertEqual(self.read("setup")["evidence"][-1]["verdict"], "REVIEW")

    def test_mismatch(self):
        with self.assertRaises(ValueError):
            self.read("R1.1", "R1.2")

    def test_truncation(self):
        p = self.root / "R1.1/capture.dlt"
        p.write_bytes(p.read_bytes()[:-2])
        with self.assertRaises(ValueError):
            self.read("R1.1")

    def test_missing_blf(self):
        with self.assertRaises(ValueError):
            v.inspect_capture(self.root / "R1.1/capture.dlt", None, self.profile)


if __name__ == "__main__":
    unittest.main()
