import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from microscopium import CheckRunner, Lean, SpecRegistry, Verdict, check


class TestLean(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.source = Path(directory.name) / "Example.lean"
        self.source.with_name("lean-toolchain").write_text("leanprover/lean4:v4.37.1")

        @check(Lean(self.source))
        def example(): ...

        (self.binding,) = SpecRegistry().collect(example)
        self.runner = CheckRunner()

    @unittest.skipUnless(shutil.which("lean"), "Lean not installed")
    def test_standard_axiom_and_version(self):
        self.source.write_text(
            "theorem eqv (p q : Prop) (h : p ↔ q) : p = q := propext h"
        )
        result = self.runner.verify(self.binding)
        self.assertEqual(result.verdict, Verdict.PASSED, result)
        self.assertEqual(result.axioms, ["propext"])
        self.assertIn("version 4.", result.lean_version)

    @unittest.skipUnless(shutil.which("lean"), "Lean not installed")
    def test_audits_every_local_declaration_on_each_run(self):
        for source, expected in [
            ("theorem ok : True := trivial\nexample : True := sorry", ["sorryAx"]),
            ("axiom custom : True\ntheorem ok : True := trivial", ["custom"]),
            (
                "def partialProof : True := sorry\ntheorem ok : True := partialProof",
                ["sorryAx"],
            ),
        ]:
            self.source.write_text(source)
            result = self.runner.verify(self.binding)
            self.assertEqual(result.verdict, Verdict.UNPROVEN, result)
            self.assertEqual(result.untrusted_axioms, expected)
            self.assertEqual(result.axioms, expected)

    @unittest.skipUnless(shutil.which("lean"), "Lean not installed")
    def test_invalid_files(self):
        for source in [
            "",
            "import Init",
            "def n := 1",
            "structure Point where\n  x : Nat",
            "theorem",
            "theorem bad : True := 1",
        ]:
            with self.subTest(source=source):
                self.source.write_text(source)
                self.assertEqual(
                    self.runner.verify(self.binding).verdict, Verdict.ERROR
                )

    @unittest.skipUnless(shutil.which("lean"), "Lean not installed")
    def test_unsolved_goals_yield_to_type_errors(self):
        source = "theorem unfinished : True ∧ True := by constructor\n"
        self.source.write_text(source)
        result = self.runner.verify(self.binding)
        self.assertEqual(result.verdict, Verdict.UNPROVEN, result)
        self.source.write_text(source + "def wrong : Nat := true")
        self.assertEqual(self.runner.verify(self.binding).verdict, Verdict.ERROR)

    @unittest.skipUnless(os.getenv("LEAN_VERSION"), "Lean compatibility matrix")
    def test_audit_compatibility(self):
        version = os.environ["LEAN_VERSION"]
        self.source.write_text("theorem ok : True := trivial")
        result = self.runner.verify(self.binding)
        self.assertIn(f"version {version},", result.lean_version or "", result)
        if version == "4.26.0":
            self.assertEqual(result.verdict, Verdict.ERROR, result)
            self.assertIn("package", result.raw_output)
            self.assertIn(version, result.reason)
            return
        self.assertEqual(result.verdict, Verdict.PASSED, result)
        self.source.with_name("lakefile.toml").write_text(
            'name = "demo"\n[[lean_lib]]\nname = "Example"'
        )
        project = self.runner.verify(self.binding)
        self.assertEqual(project.verdict, Verdict.PASSED, project)
        self.source.write_text(
            "module\nprivate axiom bad : True\npublic theorem ok : True := bad"
        )
        private = self.runner.verify(self.binding)
        self.assertEqual(private.verdict, Verdict.UNPROVEN, private)
        self.assertTrue(any(ax.endswith(".bad") for ax in private.untrusted_axioms))

    @unittest.skipUnless(os.name == "posix", "shell fixture")
    def test_incompatible_audit_reports_probed_version(self):
        self.source.write_text("theorem ok : True := trivial")
        lean = self.source.with_name("lean")
        lean.write_text(
            "#!/bin/sh\n"
            "if [ \"$1\" = --version ]; then echo 'Lean (version 4.26.0)'; exit 0; fi\n"
            "echo 'Audit.lean: invalid field package?' >&2\nexit 1\n"
        )
        lean.chmod(0o755)
        with patch.dict(os.environ, PATH=str(self.source.parent)):
            result = self.runner.verify(self.binding)
        self.assertEqual(result.verdict, Verdict.ERROR)
        self.assertIn("4.26.0", result.reason)
        self.assertIn("invalid field", result.raw_output)

    def test_tool_unavailable_or_incomplete_report(self):
        self.source.write_text("theorem ok : True := trivial")
        with patch.dict(os.environ, PATH=str(self.source.parent)):
            result = self.runner.verify(self.binding)
            self.assertEqual(result.verdict, Verdict.UNAVAILABLE)
            lean = self.source.with_name("lean")
            lean.write_text("#!/bin/sh\necho 'Lean (version 4.37.1)'\n")
            lean.chmod(0o755)
            self.assertEqual(self.runner.verify(self.binding).verdict, Verdict.ERROR)

    @unittest.skipUnless(os.name == "posix", "POSIX process groups")
    def test_timeout_kills_descendants_during_probe(self):
        self.source.write_text("theorem ok : True := trivial")
        lean = self.source.with_name("lean")
        lean.write_text("#!/bin/sh\n(/bin/sleep 0.6 && touch survived) &\nwait\n")
        lean.chmod(0o755)
        with patch.dict(os.environ, PATH=f"{self.source.parent}:{os.environ['PATH']}"):
            result = self.runner.verify(self.binding, timeout=0.2)
        self.assertEqual(result.verdict, Verdict.TIMEOUT)
        time.sleep(0.65)
        self.assertFalse(self.source.with_name("survived").exists())

    @unittest.skipUnless(shutil.which("lean"), "Lean not installed")
    def test_cli_preserves_nonblocking_warnings(self):
        self.source.write_text("theorem ok (unused : Nat) : True := trivial")
        module = self.source.with_name("model.py")
        module.write_text(
            'from microscopium import Lean, check\n@check(Lean("Example.lean"))\ndef example(): pass'
        )
        run = subprocess.run(
            [sys.executable, "-m", "microscopium.adapter.cli", "run", str(module)],
            text=True,
            capture_output=True,
        )
        self.assertEqual(run.returncode, 0, run)
        self.assertIn("unused", run.stdout)

    @unittest.skipUnless(os.name == "nt" and shutil.which("lean"), "Windows Lean")
    def test_windows_timeout_terminates_lean_children(self):
        script = self.source.with_name("child.py")
        script.write_text(
            "from pathlib import Path\nimport time\n"
            "Path('started').touch()\ntime.sleep(6)\nPath('survived').touch()"
        )
        self.source.write_text(
            "#eval do\n"
            f'  let child ← IO.Process.spawn {{cmd := "{Path(sys.executable).as_posix()}", '
            'args := #["child.py"]}\n'
            "  discard child.wait\n"
            "theorem ok : True := trivial"
        )
        result = self.runner.verify(self.binding, timeout=5)
        self.assertEqual(result.verdict, Verdict.TIMEOUT, result)
        self.assertTrue(self.source.with_name("started").exists())
        time.sleep(6.5)
        self.assertFalse(self.source.with_name("survived").exists())
