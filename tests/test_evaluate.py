import csv
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import httpx

from tools.evaluate import evaluate


class ResumeTest(unittest.TestCase):
    def test_resume_after_error(self):
        self.enterContext(patch("tools.evaluate.print"))
        temp = self.enterContext(tempfile.TemporaryDirectory())
        path = Path(temp) / "trial.csv"
        calls = []

        def reply(url, json):
            request = httpx.Request("POST", "http://127.0.0.1" + url)
            calls.append(json)
            if len(calls) == 4:
                return httpx.Response(502, request=request, json={"detail": "incomplete"})
            return httpx.Response(200, request=request, json={
                "model": "example", "mode": json["mode"], "finish_reason": "stop",
                "reaction": "До рассвета.", "source_ids": [],
            })

        with patch("tools.evaluate.httpx.Client") as client:
            service = client.return_value.__enter__.return_value
            service.get.return_value.json.return_value = {"model": "example"}
            service.post.side_effect = reply
            with self.assertRaises(httpx.HTTPStatusError):
                evaluate("http://127.0.0.1", path, 1)
            prefix = path.read_bytes()
            evaluate("http://127.0.0.1", path, 1, resume=True)
            self.assertTrue(path.read_bytes().startswith(prefix))
            self.assertEqual(calls[3], calls[5])
            self.assertEqual(len(calls), 24 + 2 + 1)  # Two warmups and a failed request
            with path.open(encoding="utf-8-sig", newline="") as data:
                rows = list(csv.DictReader(data))
            self.assertEqual(len({(r["case"], r["mode"]) for r in rows}), 24)
            service.post.reset_mock()
            evaluate("http://127.0.0.1", path, 1, resume=True)
            service.get.return_value.json.return_value = {"model": "different"}
            with self.assertRaises(ValueError):
                evaluate("http://127.0.0.1", path, 1, resume=True)
            service.post.assert_not_called()
