import json
import os
import subprocess
import sys
import tempfile
import tomllib
import unittest
from pathlib import Path

from microscopium import CheckRunner, Evidence, Lean, Relation, SuiteResult, check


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
        for records, reason in (
            (None, "No test evidence supplied"),
            ({}, "Test ID not found in supplied evidence"),
            (evidence, "Test ID not found in supplied evidence"),
        ):
            restored = SuiteResult.from_json(
                CheckRunner(evidence=records).verify(example).to_json()
            )
            self.assertEqual(restored.entries[0][0].tests["c"]["reason"], reason)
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

    def test_cli_records_lake_inputs_even_without_toolchain(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "Demo.lean").write_text("abc")
            (root / "lakefile.toml").write_text('name = "demo"')
            (root / "lake-manifest.json").write_text(
                '{"packages":[{"name":"mathlib","rev":"locked"}]}'
            )
            script = root / "sample.py"
            script.write_text(
                "from microscopium import check, Lean, Relation\n"
                "@check(Lean(project='demo',module='Demo',theorem='Demo.ok'),"
                "relation=Relation('id','test',tests=['t']))\n"
                "def example(): pass\n"
                "@check(Lean('Demo.lean', project_root='.'))\n"
                "def path_example(): pass\n"
                "@check(Lean('Demo.lean'))\n"
                "def inferred_example(): pass\n"
            )
            evidence = root / "tests.json"
            evidence.write_text(
                '{"t":{"status":"failed","reason":"预期 2"}}', encoding="utf-8"
            )
            run = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "microscopium.adapter.cli",
                    "run",
                    "--json",
                    "--evidence",
                    str(evidence),
                    "--project",
                    f"demo={root}",
                    str(script),
                ],
                capture_output=True,
                text=True,
                env={
                    **os.environ,
                    "PATH": directory,
                    "LC_ALL": "C",
                    "PYTHONUTF8": "0",
                    "PYTHONIOENCODING": "utf-8",
                },
            )
            self.assertEqual(run.returncode, 1, run)
            suite = SuiteResult.from_json(run.stdout)
            self.assertEqual(
                [entry.mathlib_version for entry, _ in suite.entries],
                ["locked", "locked", "locked"],
            )
            info, result = suite.entries[0]
            self.assertEqual(info.mathlib_version, "locked")
            self.assertEqual(
                info.proof["raw"],
                "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad",
            )
            self.assertIsNone(result.lean_version)
            self.assertEqual(info.tests["t"]["reason"], "预期 2")
            self.assertNotIn(directory, json.dumps(info.to_dict()))

    def test_checkout_version_and_legacy_reports(self):
        project = Path(__file__).resolve().parents[1] / "pyproject.toml"
        declared = tomllib.loads(project.read_text())["project"]["version"]
        self.assertEqual(SuiteResult([]).microscopium_version, declared)
        self.assertIsNone(SuiteResult.from_json('{"entries":[]}').microscopium_version)

    def test_report_schema_requires_integer_one_when_present(self):
        valid = SuiteResult.from_json('{"schema_version":1,"entries":[]}')
        self.assertEqual(valid.entries, [])
        for version in (True, 1.0, "1", None, [], {}, 2):
            text = json.dumps({"schema_version": version, "entries": []})
            with self.subTest(version=version), self.assertRaisesRegex(ValueError, "schema"):
                SuiteResult.from_json(text)

    def test_rejects_malformed_reports(self):
        for text in ("[]", "{}", '{"entries":{}}', '{"entries":[null]}'):
            with self.subTest(text=text), self.assertRaises(ValueError):
                SuiteResult.from_json(text)

    def test_rejects_ambiguous_evidence(self):
        with self.assertRaisesRegex(ValueError, "t"):
            Evidence.from_json('{"t":{"status":"failed"},"t":{"status":"passed"}}')
        with self.assertRaisesRegex(ValueError, "test"):
            CheckRunner(evidence={"test": {"status": "unknown"}})

    def test_invalid_path_does_not_abort_later_checks(self):
        @check(Lean("example.lean"))
        @check(Lean("bad\0.lean"))
        def example(): ...

        (bad, failed), (good, _) = CheckRunner().verify(example).entries
        self.assertIsNone(bad.proof["raw"])
        self.assertEqual(failed.verdict.name, "ERROR")
        self.assertTrue(good.spec.endswith("example.lean"))

    def test_empty_selection_still_requires_readable_evidence(self):
        with tempfile.TemporaryDirectory() as directory:
            missing = Path(directory) / "missing.json"
            for flags in [[], ["--json"]]:
                result = subprocess.run(
                    [
                        sys.executable,
                        "-m",
                        "microscopium.adapter.cli",
                        "run",
                        *flags,
                        "--evidence",
                        missing,
                        directory,
                    ],
                    capture_output=True,
                    text=True,
                )
                self.assertEqual(result.returncode, 2)
                self.assertIn("missing.json", result.stderr)

    @unittest.skipUnless(hasattr(os, "mkfifo"), "requires POSIX named pipes")
    def test_fifo_does_not_block_later_proof_digests(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            os.mkfifo(root / "pipe.lean")
            (root / "valid.lean").write_text("theorem ok : True := trivial")
            source = root / "batch.py"
            source.write_text(
                "from microscopium import Lean, check\n"
                "@check(Lean('valid.lean'))\n"
                "@check(Lean('pipe.lean'))\n"
                "def example(): pass\n"
            )
            run = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "microscopium.adapter.cli",
                    "run",
                    "--json",
                    source,
                ],
                capture_output=True,
                text=True,
                timeout=5,
                env={**os.environ, "PATH": directory},
            )
            self.assertEqual(run.returncode, 1, run.stderr)
            (pipe, _), (valid, _) = SuiteResult.from_json(run.stdout).entries
            self.assertIsNone(pipe.proof["raw"])
            self.assertTrue(valid.proof["raw"])
