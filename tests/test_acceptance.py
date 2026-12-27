import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from microscopium import CheckRunner, Manifest, SpecRegistry, SuiteResult, Verdict


class TestAcceptance(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name).resolve() / "lake"
        shutil.copytree(
            Path(__file__).resolve().parents[1] / "examples/lake",
            self.root,
            ignore=shutil.ignore_patterns(".lake", "__pycache__", "lake-manifest.json"),
        )
        self.source = self.root / "increments.py"
        self.addCleanup(sys.modules.pop, "increments", None)
        self.evidence = self.root / "tests.json"
        self.options = [
            "--project",
            f"demo={self.root}",
            "--evidence",
            str(self.evidence),
        ]
        self.required = ["grow", "positive", "next"]
        self.strict = ["--strict", *self.options]
        for key in self.required:
            self.strict.extend(["--require", key])

    def cli(self, *args, code=0):
        run = subprocess.run(
            [sys.executable, "-m", "microscopium.adapter.cli", *args],
            capture_output=True,
            text=True,
        )
        self.assertEqual(run.returncode, code, run)
        return run.stdout

    def test_example_manifest(self):
        bindings = SpecRegistry().collect(self.source)
        counter = sys.modules["increments"].Counter()
        self.assertEqual(counter.add(0), 1)
        self.assertEqual(counter.next(1), 2)
        manifest = Manifest.build(
            bindings,
            projects={"demo": self.root},
            strict=True,
            required=self.required,
            evidence=json.loads(self.evidence.read_text()),
        )
        self.assertTrue(manifest.passed, manifest.coverage)
        self.assertEqual(
            [(row["function"], row["theorem"]) for row in manifest.relations],
            [
                ("increments.Counter.add", "Demo.grow"),
                ("increments.Counter.next", "Demo.grow"),
                ("increments.Counter.add", "Demo.positive"),
            ],
        )
        output = self.cli("manifest", *self.strict, self.source)
        self.assertEqual(json.loads(output), manifest.to_dict())

    @unittest.skipUnless(shutil.which("lake"), "Lake not installed")
    def test_lake_reports(self):
        bindings = SpecRegistry().collect(self.source)
        runner = CheckRunner(
            projects={"demo": self.root},
            evidence=json.loads(self.evidence.read_text()),
        )
        suite = runner.verify_all(bindings)
        report = SuiteResult.from_json(
            self.cli("run", "--json", *self.options, self.source)
        )
        self.assertTrue(report.tests_passed)
        self.assertEqual(len(report.entries), 3)
        for (info, result), (expected, proof) in zip(
            report.entries, suite.entries, strict=True
        ):
            self.assertEqual(info, expected)
            self.assertEqual(result.verdict, Verdict.PASSED, result)
            self.assertEqual(result.verdict, proof.verdict)
            self.assertEqual(result.lean_version, proof.lean_version)
            self.assertTrue(result.lean_version)

    def test_deleted_binding(self):
        before = self.cli("manifest", *self.strict, self.source)
        source = self.source.read_text()
        self.source.write_text(
            source[: source.rindex("    @check(")]
            + source[source.index("    def next") :]
        )
        after = self.cli("manifest", *self.strict, self.source, code=1)
        self.assertIn(
            {"id": "next", "reason": "missing_relation"},
            json.loads(after)["coverage"]["gaps"],
        )
        paths = [self.root / "before.json", self.root / "after.json"]
        for path, data in zip(paths, (before, after)):
            path.write_text(data)
        diff = json.loads(self.cli("diff", *paths))
        self.assertEqual(
            diff, Manifest.from_json(before).diff(Manifest.from_json(after))
        )
        self.assertEqual([change["kinds"] for change in diff["changes"]], [["removed"]])

    @unittest.skipUnless(shutil.which("lake"), "Lake not installed")
    def test_proof_failures(self):
        (self.root / "Demo.lean").write_text(
            "theorem Demo.grow (n : Nat) : n < n + 1 := by sorry\n"
        )
        output = self.cli("run", "--json", *self.options, self.source, code=1)
        results = {
            info.relation["id"]: result
            for info, result in SuiteResult.from_json(output).entries
        }
        self.assertEqual(results["grow"].verdict, Verdict.UNPROVEN)
        self.assertIn("sorryAx", results["grow"].untrusted_axioms)
        self.assertEqual(results["positive"].verdict, Verdict.ERROR)
        self.assertIn("Demo.positive", results["positive"].reason)

    @unittest.skipUnless(shutil.which("lake"), "Lake not installed")
    def test_failed_test_with_valid_proof(self):
        evidence = json.loads(self.evidence.read_text())
        evidence["next_one"] = {"status": "failed", "reason": "expected 2"}
        self.evidence.write_text(json.dumps(evidence))
        output = self.cli("run", "--json", *self.options, self.source, code=1)
        suite = SuiteResult.from_json(output)
        self.assertFalse(suite.tests_passed)
        for info, result in suite.entries:
            self.assertEqual(result.verdict, Verdict.PASSED)
            if info.relation["id"] == "next":
                self.assertEqual(info.tests["next_one"], evidence["next_one"])
        manifest = json.loads(self.cli("manifest", *self.strict, self.source, code=1))
        self.assertIn(
            {"id": "next", "test": "next_one", "reason": "test_failed"},
            manifest["coverage"]["gaps"],
        )
