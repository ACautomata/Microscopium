import subprocess
import sys
import tempfile
from pathlib import Path
import unittest

from microscopium import Lean, Manifest, Relation, SpecRegistry, check


class TestManifest(unittest.TestCase):
    def test_removed_last_binding_names_both_missing_targets(self):
        result = Manifest.build(
            [], strict=True, required=["r1"], required_functions=["example.run"]
        )
        self.assertFalse(result.passed)
        gaps = result.to_dict()["coverage"]["gaps"]
        self.assertIn({"reason": "empty"}, gaps)
        self.assertIn({"reason": "missing_relation", "id": "r1"}, gaps)
        self.assertIn({"reason": "missing_function", "function": "example.run"}, gaps)
        self.assertTrue(Manifest.build([]).passed)

    def test_order_independent_module_relations(self):
        @check(
            Lean(project="demo", module="Demo", theorem="Demo.ok"),
            relation=Relation("z", "ok"),
        )
        @check(
            Lean(project="demo", module="Demo", theorem="Demo.ok"),
            relation=Relation("a", "ok"),
        )
        def example(): ...

        bindings = SpecRegistry().collect(example)
        name = f"{example.__module__}.{example.__qualname__}"
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        root = Path(directory.name)
        (root / "Demo.lean").write_text("theorem Demo.ok : True := trivial")
        options = dict(
            strict=True,
            projects={"demo": root},
            required=["z"],
            required_functions=[name],
        )
        one = Manifest.build(bindings, **options)
        two = Manifest.build(reversed(bindings), **options)
        self.assertEqual(one.to_json(), two.to_json())
        self.assertEqual([row["id"] for row in one.relations], ["a", "z"])
        self.assertEqual(one.relations[0]["function"], name)
        self.assertEqual(one.relations[1]["theorem"], "Demo.ok")
        self.assertEqual(one.coverage["gaps"], [])
        with self.assertRaisesRegex(ValueError, "Duplicate.*a"):
            Manifest.build(bindings + bindings, strict=True)

    def test_required_evidence_must_pass_in_strict_mode(self):
        @check(
            Lean(project="demo", module="Demo", theorem="Demo.ok"),
            relation=Relation("r", "ok", tests=["t"]),
        )
        def example(): ...

        bindings = SpecRegistry().collect(example)
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "Demo.lean").write_text("theorem Demo.ok : True := trivial")
            options = dict(strict=True, projects={"demo": root})
            for status in ["skipped", "missing", "failed", "passed"]:
                evidence = {} if status == "missing" else {"t": {"status": status}}
                manifest = Manifest.build(bindings, **options, evidence=evidence)
                self.assertEqual(manifest.passed, status == "passed")
                if not manifest.passed:
                    self.assertIn(
                        {"reason": "test_" + status, "id": "r", "test": "t"},
                        manifest.coverage["gaps"],
                    )

    def test_failed_source_resolution_is_a_path_free_gap(self):
        @check(
            Lean(project="demo", module="Demo", theorem="Demo.ok"),
            relation=Relation("r", "ok"),
        )
        def example(): ...

        with tempfile.TemporaryDirectory() as directory:
            options = dict(strict=True, projects={"demo": Path(directory)})
            result = Manifest.build(SpecRegistry().collect(example), **options)
            self.assertFalse(result.passed)
            self.assertNotIn(directory, result.to_json())
            self.assertIn(
                {"reason": "unresolved_module", "id": "r"}, result.coverage["gaps"]
            )
            self.assertIsNone(result.relations[0]["proof"]["raw"])
            self.assertTrue(result.relations[0]["implementation"]["ast"])

    def test_cli_matches_api_across_checkouts(self):
        for index in range(2):
            with tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                source = root / "coverage_sample.py"
                source.write_text(
                    "from microscopium import check, Relation, Lean\n"
                    "@check(Lean(project='demo', module='Demo', theorem='Demo.ok'),"
                    "relation=Relation('r', 'ok', tests=['test1']))\n"
                    "def run(): pass\n"
                )
                (root / "Demo.lean").write_text("theorem Demo.ok : True := trivial")
                evidence = root / "evidence.json"
                evidence.write_text('{"test1":{"status":"passed"}}')
                command = [
                    sys.executable,
                    "-m",
                    "microscopium.adapter.cli",
                    "manifest",
                    "--project",
                    f"demo={directory}",
                    "--strict",
                    "--require-function",
                    "coverage_sample.run",
                    "--require",
                    "r",
                    str(source),
                ]
                failed = subprocess.run(command, capture_output=True, text=True)
                self.assertEqual(failed.returncode, 1, failed.stderr)
                self.assertIn("test_missing", failed.stdout)
                passed = subprocess.run(
                    command + ["--evidence", str(evidence)],
                    capture_output=True,
                    text=True,
                )
                self.assertEqual(passed.returncode, 0, passed.stderr)
                if not index:
                    self.addCleanup(sys.modules.pop, "coverage_sample", None)
                    expected = Manifest.build(
                        SpecRegistry().collect(source),
                        strict=True,
                        projects={"demo": root},
                        required=["r"],
                        required_functions=["coverage_sample.run"],
                        evidence={"test1": {"status": "passed"}},
                    )
                    self.assertTrue(expected.passed)
                self.assertEqual(passed.stdout.strip(), expected.to_json())

    def test_strict_mode_rechecks_even_previously_resolved_sources(self):
        @check(
            Lean(project="demo", module="Demo", theorem="Demo.ok"),
            relation=Relation("r", "ok"),
        )
        def example(): ...

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "Demo.lean").write_text("theorem Demo.ok : True := trivial")
            registry = SpecRegistry()
            registry.runner.projects["demo"] = root
            (binding,) = registry.collect(example)
            resolved = registry.runner.resolve(binding)
            result = Manifest.build([resolved], strict=True, required=iter(["r"]))
            self.assertFalse(result.passed)
            self.assertEqual(result.coverage["required"], ["r"])

    def test_strict_coverage_reports_unidentified_modules_only(self):
        proof = Lean(project="demo", module="Demo", theorem="Demo.ok")

        @check(proof, relation=Relation("r", "ok"))
        @check(proof)
        @check(Lean("legacy.lean"))
        def example(): ...

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "Demo.lean").touch()
            result = Manifest.build(
                SpecRegistry().collect(example), strict=True, projects={"demo": root}
            )
            self.assertFalse(result.passed)
            (gap,) = result.coverage["gaps"]
            self.assertEqual(gap["reason"], "missing_relation_id")
            self.assertEqual(gap["module"], "Demo")
            self.assertTrue(gap["function"].endswith("example"))

    def test_rejects_invalid_coverage_targets(self):
        for field in ("required", "required_functions"):
            for target in ("", " ", None, []):
                with (
                    self.subTest(field=field, target=target),
                    self.assertRaises(ValueError),
                ):
                    Manifest.build([], **{field: [target]})
