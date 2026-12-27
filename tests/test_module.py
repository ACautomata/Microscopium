import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from microscopium import CheckRunner, Lean, SpecRegistry, SuiteResult, Verdict, check


class TestModule(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        (self.root / "lean-toolchain").write_text("leanprover/lean4:v4.37.1")
        (self.root / "lakefile.toml").write_text(
            'name = "demo"\n[[lean_lib]]\nname = "Demo"'
        )
        (self.root / "Demo").mkdir()
        self.source = self.root / "Demo" / "Proof.lean"
        self.source.write_text("theorem Demo.ok : True := trivial")

    def create_symlink(self, target):
        try:
            self.source.symlink_to(target)
        except (OSError, NotImplementedError) as error:
            self.skipTest(f"Cannot create symlinks: {error}")

    def test_module_without_toolchain(self):
        with patch.dict(os.environ, PATH=str(self.root)):

            @check(Lean(project="demo", module="Demo.Proof", theorem="Demo.ok"))
            def example():
                return 42

            self.assertEqual(example(), 42)
            (binding,) = SpecRegistry().collect(example)
            self.assertIsNone(binding.spec)
            result = CheckRunner(projects={"demo": self.root}).verify(binding)
            self.assertEqual(result.verdict, Verdict.UNAVAILABLE, result)

    def test_invalid_module_inputs(self):
        runner = CheckRunner(projects={"demo": self.root})
        for invalid in [
            dict(module="../Demo.Proof"),
            dict(module="Demo.Proof.lean"),
            dict(project="/demo"),
            dict(theorem="Demo/ok"),
            dict(theorem=None),
            dict(project_root=self.root),
            dict(path=self.source),
        ]:
            with self.subTest(invalid=invalid):
                fields = dict(project="demo", module="Demo.Proof", theorem="Demo.ok")
                with self.assertRaises(ValueError):
                    Lean(**(fields | invalid))

        @check(Lean(project="demo", module="Demo.Proof", theorem="Demo.ok"))
        def example(): ...

        (binding,) = SpecRegistry().collect(example)
        for projects in [{}, {"demo": "."}]:
            result = CheckRunner(projects=projects).verify(binding)
            self.assertEqual(result.verdict, Verdict.ERROR)
            self.assertIn("demo", result.reason)
        self.source.unlink()
        with self.subTest(symlink=Path(__file__).resolve()):
            self.create_symlink(Path(__file__).resolve())
            result = runner.verify(binding)
            self.assertEqual(result.verdict, Verdict.ERROR)
            self.assertIn("outside", result.reason)

    @unittest.skipUnless(shutil.which("lake"), "Lake not installed")
    def test_relocated_cli_and_module_ownership(self):
        target = self.root / "example.py"
        target.write_text(
            "from microscopium import Lean, check\n"
            "@check(Lean(project='demo', module='Demo.Proof', theorem='Demo.ok'))\n"
            "def example(): pass\n"
        )
        command = [
            sys.executable,
            "-m",
            "microscopium.adapter.cli",
            "run",
            "--json",
            "--project",
            f"demo={self.root}",
            str(target),
        ]
        run = subprocess.run(command, text=True, capture_output=True)
        self.assertEqual(run.returncode, 0, run)
        ((info, result),) = SuiteResult.from_json(run.stdout).entries
        self.assertEqual((info.project, info.lean_module), ("demo", "Demo.Proof"))
        self.assertEqual(result.verdict, Verdict.PASSED)
        duplicate = subprocess.run(
            [*command, "--project", f"demo={self.root.parent}"],
            text=True,
            capture_output=True,
        )
        self.assertEqual(duplicate.returncode, 2)
        self.assertIn("Duplicate", duplicate.stderr)

        @check(Lean(project="demo", module="Demo.Proof", theorem="Demo.ok"))
        def example(): ...

        (binding,) = SpecRegistry().collect(example)
        runner = CheckRunner(projects={"demo": self.root})
        other = self.source.with_name("Other.lean")
        self.source.rename(other)
        with self.subTest(symlink=other):
            self.create_symlink(other)
            result = runner.verify(binding)
            self.assertEqual(result.verdict, Verdict.ERROR, result)
            self.assertIn("Demo.Other", result.reason)
            self.source.unlink()
        self.source.write_text("import Demo.Other\ntheorem localOk : True := Demo.ok")
        result = runner.verify(binding)
        self.assertEqual(result.verdict, Verdict.ERROR, result)
        self.assertIn("Demo.ok", result.reason)

    def test_ambiguous_source_roots(self):
        @check(Lean(project="demo", module="Demo.Proof", theorem="Demo.ok"))
        def example(): ...

        (binding,) = SpecRegistry().collect(example)
        runner = CheckRunner(projects={"demo": self.root})
        nested = self.root / "src" / "Demo" / "Proof.lean"
        nested.parent.mkdir(parents=True)
        nested.write_text(self.source.read_text())
        with self.assertRaisesRegex(ValueError, "Ambiguous"):
            runner.resolve(binding)
        self.source.unlink()
        self.assertEqual(runner.resolve(binding).spec, nested.resolve())
