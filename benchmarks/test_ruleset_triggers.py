"""Offline selection tests against the shipped ruleset, not model accuracy tests."""
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import ruleset


class RulesetTriggerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.doc, errors = ruleset.load(ROOT / "rulesets" / "engineering-standard.json")
        if errors:
            raise AssertionError(errors)
        cls.checks = {check["id"]: check for check in cls.doc["checks"]}
        key = json.loads((ROOT / "benchmarks" / "ground-truth.json").read_text(encoding="utf-8"))
        cls.anchors = {defect["id"]: defect["anchor"] for defect in key["defects"]}

    def selected(self, check_id, line, path="src/Example.cs"):
        check = self.checks[check_id]
        return ruleset.scoped(check, path) and (
            not check["_triggers"] or any(trigger.search(line) for trigger in check["_triggers"])
        )

    def test_seeded_direct_trigger_coverage(self):
        cases = {
            "B05": "std-resource-leak",
            "B06": "std-blocking-async",
            "B08": "std-loose-schema",
            "B09": "std-shared-mutation",
            "B10": "std-magic-value",
            "B11": "std-loose-schema",
            "B14": "std-weak-typing",
            "B15": "std-secret-in-logs",
            "B16": "std-unbounded-external-call",
        }
        for defect, check in cases.items():
            with self.subTest(defect=defect, check=check):
                self.assertTrue(self.selected(check, self.anchors[defect]))

    def test_optional_signature_supplies_context_trigger(self):
        self.assertTrue(self.selected("std-unvalidated-optional", "int Count(string? input)"))

    def test_json_access_selects_check_even_when_validation_is_present(self):
        self.assertTrue(self.selected("std-loose-schema",
                                      'if (element.TryGetProperty("count", out var count))'))
        self.assertFalse(self.selected("std-loose-schema", "return GetPropertyName();"))
        self.assertFalse(self.selected("std-loose-schema", self.anchors["B08"], "notes.txt"))

    def test_catalog_coverage(self):
        self.assertEqual([], ruleset.coverage(self.doc, ROOT / "rules" / "engineering-rules.json"))


if __name__ == "__main__":
    unittest.main()
