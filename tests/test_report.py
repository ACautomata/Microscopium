import json
import unittest

from microscopium import CheckRunner, Lean, Relation, SuiteResult, check


class TestReport(unittest.TestCase):
    def test_report_records_unresolved_targets_and_test_evidence(self):
        @check(
            Lean(project="demo", module="Demo", theorem="Demo.ok"),
            relation=Relation("r", "identity", tests=["a", "b", "c"]),
        )
        def example(x):
            return x

        evidence = {
            "a": {"status": "failed", "reason": "wrong"},
            "b": {"status": "skipped"},
        }
        suite = CheckRunner(evidence=evidence).verify(example)
        report = json.loads(suite.to_json())
        self.assertEqual(report["schema_version"], 1)
        self.assertIn("microscopium_version", report)
        info, result = suite.entries[0]
        self.assertEqual(info.relation["id"], "r")
        self.assertIn("Unknown Lean project", result.reason)
        self.assertEqual(info.tests["a"], evidence["a"])
        self.assertEqual(info.tests["b"]["status"], "skipped")
        self.assertEqual(info.tests["c"]["status"], "missing")
        self.assertEqual(info.implementation["algorithm"], "sha256")
        self.assertEqual(len(info.implementation["ast"]), 64)
        self.assertEqual(len(info.implementation["raw"]), 64)
        self.assertIsNone(info.proof["raw"])
        self.assertIsNone(info.mathlib_version)
        self.assertEqual(SuiteResult.from_json(suite.to_json()), suite)

    def test_records_git_revision_of_function(self):
        @check(Lean("example.lean"))
        def example(): ...

        info, _ = CheckRunner().verify(example).entries[0]
        self.assertRegex(info.git_sha, r"^[0-9a-f]{40}$")
