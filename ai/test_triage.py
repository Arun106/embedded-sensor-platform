import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import triage as t


class TestTriage(unittest.TestCase):
    def parse(self, body, suffix=".xml", release=None):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / ("sample" + suffix)
            p.write_text(body)
            return list(t.extract(p, release))

    def test_junit(self):
        rows = self.parse('<testsuite><testcase name="x"><failure message="AssertionError"/></testcase></testsuite>')
        self.assertEqual(rows[0]["signals"], ["assertionerror"])

    def test_robot(self):
        self.assertEqual(len(self.parse('<robot><test name="a"><status status="FAIL"/></test></robot>')), 1)

    def test_dtd(self):
        with self.assertRaises(ValueError):
            self.parse('<!DOCTYPE root><testsuite/>')

    def test_logs(self):
        rows = self.parse("token=secret connection refused\nTRIAGE_EXIT=255", ".log")
        self.assertNotIn("secret", str(rows))
        self.assertEqual(rows[1]["exit"], 255)

    def test_adas(self):
        data = json.dumps([dict(release="R1.1", total=2, results=[
            dict(verdict="FAIL", latency_ms=140), dict(verdict="PASS")])])
        self.assertEqual(self.parse(data, ".json", "R1.1")[0]["latency_ms"], 140)
        with self.assertRaises(ValueError):
            self.parse(data, ".json", "R2")

    @patch("triage.http.client.HTTPConnection")
    def test_qwen_limits(self, client):
        conn = client.return_value
        response = conn.getresponse.return_value
        response.status = 200
        for payload, reason in [
            ({"done_reason": "length"}, "Generation limit"),
            ({"message": {"content": ""}}, "Empty model"),
        ]:
            response.read.return_value = json.dumps(payload)
            with self.assertRaisesRegex(ValueError, reason):
                t.analyse([{"id": 1}], "host", "qwen3.5:4b")
            self.assertIs(json.loads(conn.request.call_args.args[2])["think"], False)
        response.status = 404
        with self.assertRaisesRegex(ValueError, "HTTP 404"):
            t.analyse([{"id": 1}], "host", "qwen3.5:4b")

    @patch("triage.http.client.HTTPConnection")
    def test_chat(self, client):
        conn = client.return_value
        response = conn.getresponse.return_value
        response.status = 200
        obj = dict(category="test", hypothesis="Timing regression", next_check="Inspect trace", evidence_id=1)
        for data in (obj, dict(obj, evidence_id=2), dict(obj, command="run"), dict(obj, evidence_id=True)):
            response.read.return_value = json.dumps({"message": {"content": json.dumps(data)}})
            if data is obj:
                self.assertEqual(t.analyse([{"id": 1, "test": "private"}], "host", "model"), obj)
                self.assertNotIn("private", conn.request.call_args.args[2])
            else:
                with self.assertRaises(ValueError):
                    t.analyse([{"id": 1}], "host", "model")


if __name__ == "__main__":
    unittest.main()
