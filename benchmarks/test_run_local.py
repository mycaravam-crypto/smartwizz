"""No provider, GitHub Actions or external service needed."""
import unittest
import tempfile
from pathlib import Path
from run_local import local_endpoint, summarize_report, prepare_config


class RunnerTests(unittest.TestCase):
    def report(self):
        return {"cacheHit": False, "maxParallelRequests": 4, "models": ["local"],
                "mode": "full", "historicalRevalidationRequests": 0, "skippedFiles": [],
                "requests": 9, "requestTimings": [
                    {"model": "local", "standardsOnly": i == 8,
                     "attempts": 2 if i == 0 else 1, "elapsedMilliseconds": 10}
                    for i in range(9)],
                "reviewElapsedMilliseconds": 50, "endToEndMilliseconds": 60,
                "rejected": [], "findings": [], "reviewedFiles": 8}

    def test_loopback_only(self):
        for endpoint in ("http://localhost:11434/v1", "http://127.0.0.1:8000", "http://[::1]:8000"):
            self.assertTrue(local_endpoint(endpoint))
        for endpoint in ("https://api.example.com/v1", "http://localhost.example.com",
                         "http://user:secret@localhost", "http://localhost/?key=secret"):
            self.assertFalse(local_endpoint(endpoint))

    def test_rejects_case_insensitive_config_overrides(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "config.json"
            for text in (
                '{"provider":{"endpoint":"http://localhost:8000","Endpoint":"https://example.com","model":"local"}}',
                '{"provider":{"endpoint":"http://localhost:8000","model":"local","FallbackModels":["remote"]}}',
                '{"provider":{"endpoint":"http://localhost:8000","model":"local"},"Review":{"maxParallelRequests":8}}',
            ):
                path.write_text(text, encoding="utf-8")
                with self.assertRaises(ValueError):
                    prepare_config(path)
            path.write_text('{"provider":{"endpoint":"http://localhost:8000","model":"local"}}',
                            encoding="utf-8")
            self.assertEqual("local", prepare_config(path)["provider"]["model"])

    def test_counts_batches_not_passes_and_retries(self):
        result = summarize_report(self.report(), 4, "local")
        self.assertEqual(8, result["batches"])
        self.assertEqual(9, result["requests"])
        self.assertEqual(10, result["attempts"])
        self.assertEqual(1, result["retries"])
        self.assertEqual(90, result["cumulativeCallMilliseconds"])
        self.assertIsNone(result["promptTokens"])

    def test_rejects_noncomparable_reports(self):
        for field, value in (("cacheHit", True), ("maxParallelRequests", 2),
                             ("models", ["fallback"]), ("mode", "incremental"),
                             ("skippedFiles", ["too large"]), ("requests", 3)):
            with self.subTest(field=field):
                report = self.report()
                report[field] = value
                with self.assertRaises(ValueError):
                    summarize_report(report, 4, "local")

    def test_rejects_insufficient_independent_batches(self):
        report = self.report()
        report["requestTimings"][0]["standardsOnly"] = True
        with self.assertRaises(ValueError):
            summarize_report(report, 4, "local")


if __name__ == "__main__":
    unittest.main()
