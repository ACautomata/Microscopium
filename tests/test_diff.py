import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from microscopium import Lean, Manifest, Relation, SpecRegistry, check


class TestDiff(unittest.TestCase):
    def setUp(self):
        @check(
            Lean(project="demo", module="Demo", theorem="Demo.ok"),
            relation=Relation("r", "ok"),
        )
        def example():
            return 1

        self.before = Manifest.build(SpecRegistry().collect(example))
        self.row = self.before.relations[0]

    def test_stable_id_tracks_simultaneous_changes(self):
        changed = self.row | {
            "function": "demo.renamed",
            "theorem": "Demo.other",
            "conditions": [{"kind": "domain", "expression": "x > 0"}],
            "mapping": {"x": "n"},
            "tests": ["test_positive"],
        }
        removed = self.row | {"id": "z"}
        self.before.relations.append(removed)
        added = self.row | {"id": "a"}
        after = Manifest([changed, added], self.before.coverage)
        self.assertEqual(self.before.diff(self.before)["changes"], [])
        self.assertEqual(
            self.before.diff(after)["changes"],
            [
                {"id": "a", "kinds": ["added"], "before": None, "after": added},
                {
                    "id": "r",
                    "kinds": ["renamed", "theorem", "conditions", "mapping", "tests"],
                    "before": self.row,
                    "after": changed,
                },
                {"id": "z", "kinds": ["removed"], "before": removed, "after": None},
            ],
        )

    def test_binding_changes_leave_implementation_unchanged(self):
        with tempfile.TemporaryDirectory() as directory:
            versions = []
            for index, alias in enumerate(["check", "check", "verify"]):
                source = Path(directory) / f"binding_version_{index}.py"
                source.write_text(
                    f"from microscopium import Lean, Relation, check as {alias}\n"
                    f"@{alias}(\n"
                    f"    Lean(project='demo', module='Demo', theorem='Demo.t{index}'),\n"
                    "    relation=Relation('r', 'ok'))\n"
                    "def run(x): return x\n"
                )
                self.addCleanup(sys.modules.pop, source.stem, None)
                versions.append(Manifest.build(SpecRegistry().collect(source)))
            for version in versions[1:]:
                (change,) = versions[0].diff(version)["changes"]
                self.assertEqual(change["kinds"], ["renamed", "theorem"])

    def test_foreign_check_decorator_is_part_of_implementation(self):
        with tempfile.TemporaryDirectory() as directory:
            versions = []
            for index in range(2):
                source = Path(directory) / f"foreign_check_{index}.py"
                source.write_text(
                    "from microscopium import Lean, Relation, check as verify\n"
                    "def check(value): return lambda fn: fn\n"
                    "@verify(Lean(project='demo', module='Demo', theorem='Demo.ok'), "
                    "relation=Relation('r', 'ok'))\n"
                    f"@check({index})\n"
                    "def run(x): return x\n"
                )
                self.addCleanup(sys.modules.pop, source.stem, None)
                versions.append(Manifest.build(SpecRegistry().collect(source)))
            (change,) = versions[0].diff(versions[1])["changes"]
            self.assertIn("syntax", change["kinds"])

    def test_identical_source_ignores_interpreter_ast_differences(self):
        after = Manifest.from_json(self.before.to_json())
        self.assertIsNotNone(self.row["implementation"]["raw"])
        after.relations[0]["implementation"]["ast"] = "0" * 64
        self.assertEqual(self.before.diff(after)["changes"], [])

    def test_source_changes_keep_both_raw_digests(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            versions = []
            for index, body in enumerate(["x+1", "x + 1", "x + 2"]):
                name = f"diff_example_{index}"
                source = root / f"{name}.py"
                source.write_text(
                    "from microscopium import Lean, Relation, check\n"
                    "class Example:\n"
                    "    @check(Lean(project='demo', module='Demo', theorem='Demo.ok'), "
                    "relation=Relation('r', 'ok'))\n"
                    "    def run(self, x):\n"
                    "        '''method\nflush left'''\n"
                    f"        return {body}\n"
                )
                self.addCleanup(sys.modules.pop, name, None)
                (root / "Demo.lean").write_text(f"-- version {index}")
                version = Manifest.build(
                    SpecRegistry().collect(source), projects={"demo": root}, strict=True
                )
                self.assertNotIn("unresolved_function", version.to_json())
                version.relations[0]["function"] = "demo.run"
                versions.append(version)
            original, formatted, modified = versions
            (change,) = original.diff(formatted)["changes"]
            self.assertEqual(change["kinds"], ["formatting", "proof"])
            for field in ("implementation", "proof"):
                self.assertEqual(change["before"][field]["algorithm"], "sha256")
                self.assertNotEqual(
                    change["before"][field]["raw"], change["after"][field]["raw"]
                )
            (change,) = formatted.diff(modified)["changes"]
            self.assertEqual(change["kinds"], ["syntax", "proof"])

    def test_invalid_baseline_is_not_an_empty_manifest(self):
        self.assertEqual(Manifest.from_json(self.before.to_json()), self.before)
        valid = self.before.to_dict()
        for invalid in [
            {},
            valid | {"schema_version": 2},
            valid | {"coverage": {"passed": True}},
            valid | {"coverage": valid["coverage"] | {"passed": False}},
            valid | {"coverage": valid["coverage"] | {"required": "r"}},
            valid | {"coverage": valid["coverage"] | {"gaps": [{}], "passed": False}},
            valid | {"relations": [self.row, self.row]},
            valid | {"relations": [{}]},
            valid | {"relations": [self.row | {"proof": {}}]},
            valid | {"relations": [self.row | {"tests": "x"}]},
            valid | {"relations": [self.row | {"conditions": ""}]},
            valid | {"relations": [self.row | {"unknown": "ignored"}]},
        ]:
            with self.assertRaises(ValueError):
                Manifest.from_json(json.dumps(invalid))
        self.before.relations.append(self.row)
        with self.assertRaises(ValueError):
            self.before.diff(Manifest.build([]))

    def test_cli_compares_files_without_imposing_a_gate(self):
        with tempfile.TemporaryDirectory() as directory:
            old, new = Path(directory) / "old.json", Path(directory) / "new.json"
            after = Manifest.build([], strict=True)
            old.write_text(self.before.to_json())
            new.write_text(after.to_json())
            command = [
                sys.executable,
                "-m",
                "microscopium.adapter.cli",
                "diff",
                old,
                new,
            ]
            result = subprocess.run(command, capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(json.loads(result.stdout), self.before.diff(after))
            old.write_text("{}")
            result = subprocess.run(command, capture_output=True, text=True)
            self.assertEqual(result.returncode, 2)
            self.assertIn("manifest", result.stderr)
            self.assertEqual(result.stdout, "")
