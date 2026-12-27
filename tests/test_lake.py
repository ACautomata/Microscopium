import os
from unittest.mock import patch
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from microscopium import CheckRunner, Lean, SpecRegistry, Verdict, check


@unittest.skipUnless(shutil.which("lake"), "Lake not installed")
class TestLake(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        (self.root / "lean-toolchain").write_text("leanprover/lean4:v4.37.1")
        (self.root / "lakefile.toml").write_text(
            'name = "demo"\n[leanOptions]\nautoImplicit = false\n[[lean_lib]]\nname = "Demo"'
        )
        (self.root / "Demo").mkdir()
        self.source = self.root / "Demo" / "Proof.lean"
        self.source.write_text("theorem ok : True := trivial")

    def binding(self, **options):
        @check(Lean(self.source, **options))
        def example(): ...

        (binding,) = SpecRegistry().collect(example)
        return binding

    def test_unsolved_goals_keep_project_imports_and_diagnostics(self):
        self.source.with_name("Sub.lean").write_text("theorem dep : True := trivial")
        proof = (
            "import Demo.Sub\ntheorem complete : True := dep\n"
            "theorem unfinished : True ∧ True := by constructor\n"
        )
        self.source.write_text(proof)
        for theorem in (None, "complete"):
            with self.subTest(theorem=theorem):
                result = CheckRunner().verify(self.binding(theorem=theorem))
                self.assertEqual(result.verdict, Verdict.UNPROVEN, result)
                self.assertIn("Tactic.unsolvedGoals", result.raw_output)
                self.assertNotIn("No such file", result.raw_output)
                self.assertNotIn("uncaught exception", result.raw_output)
        self.source.write_text(proof + "def invalid : Nat := True")
        result = CheckRunner().verify(self.binding(theorem="complete"))
        self.assertEqual(result.verdict, Verdict.ERROR, result)

    def test_rechecks_imports_after_edits(self):
        self.source.write_text("import Demo.Sub\ntheorem ok : True := dep")
        dep = self.source.with_name("Sub.lean")
        dep.write_text("theorem dep : True := trivial")
        runner = CheckRunner()
        binding = self.binding()
        result = runner.verify(binding)
        self.assertEqual(result.verdict, Verdict.PASSED, result)
        self.assertIn("4.37.1", result.lean_version)
        dep.write_text("theorem dep : True := sorry")
        result = runner.verify(binding)
        self.assertEqual(result.verdict, Verdict.UNPROVEN, result)
        self.assertEqual(result.untrusted_axioms, ["sorryAx"])
        self.assertIn("sorry", result.raw_output)

    def test_nearest_project_failure_and_explicit_override(self):
        (self.source.parent / "lakefile.lean").write_text("broken configuration")
        runner = CheckRunner()
        result = runner.verify(self.binding())
        self.assertEqual(result.verdict, Verdict.ERROR, result)
        self.assertIn("lakefile", result.raw_output)
        binding = self.binding(project_root=self.root)
        result = runner.verify(binding)
        self.assertEqual(result.verdict, Verdict.PASSED, result)
        for invalid in [self.root.parent, self.root / "other"]:
            result = runner.verify(self.binding(project_root=invalid))
            self.assertEqual(result.verdict, Verdict.ERROR)

    def test_unknown_module_cannot_pass_as_standalone(self):
        self.source = self.root / "Unrelated.lean"
        self.source.write_text("theorem ok : True := trivial")
        result = CheckRunner().verify(self.binding())
        self.assertEqual(result.verdict, Verdict.ERROR, result)

    def test_project_disables_auto_implicit_parameters(self):
        self.source.write_text("theorem ok (x : α) : x = x := rfl")
        result = CheckRunner().verify(self.binding())
        self.assertEqual(result.verdict, Verdict.ERROR, result)
        self.assertIn("α", result.raw_output)

    def test_project_extra_lean_arguments_are_enforced(self):
        (self.root / "lakefile.toml").write_text(
            'name = "demo"\nmoreLeanArgs = ["-DautoImplicit=false"]\n[[lean_lib]]\nname = "Demo"'
        )
        self.source.write_text("theorem ok (x : α) : x = x := rfl")
        result = CheckRunner().verify(self.binding())
        self.assertEqual(result.verdict, Verdict.ERROR, result)

    @unittest.skipUnless(os.name == "posix", "Uses a shell stub")
    def test_missing_lake_is_unavailable(self):
        lean = self.root / "lean"
        lean.write_text("#!/bin/sh\necho 'Lean (version 4.37.1)'\n")
        lean.chmod(0o755)
        with patch.dict(os.environ, PATH=str(self.root)):
            result = CheckRunner().verify(self.binding())
        self.assertEqual(result.verdict, Verdict.UNAVAILABLE)

    def test_missing_lake_without_filename_is_unavailable(self):
        launch = subprocess.Popen

        def without_lake(command, **kwargs):
            if command[0] == "lake":
                # Windows CreateProcess reports no filename for a missing tool.
                raise FileNotFoundError(2, "File not found")
            return launch(command, **kwargs)

        with patch("subprocess.Popen", side_effect=without_lake):
            result = CheckRunner().verify(self.binding())
        self.assertEqual(result.verdict, Verdict.UNAVAILABLE)
        self.assertIn("lake", result.reason)

    def test_audit_uses_the_proof_selected_by_compiler_options(self):
        self.source.write_text(
            "import Lean\nopen Lean\naxiom bad : True\n"
            "theorem ok : True := by_elab\n"
            "  if (← getOptions).getBool `autoImplicit true then\n"
            "    return mkConst ``True.intro\n"
            "  else\n"
            "    return mkConst ``bad\n#print axioms ok"
        )
        for options, expected in [
            ('moreLeanArgs = ["-DautoImplicit=false"]', Verdict.UNPROVEN),
            ("moreServerOptions = {autoImplicit = false}", Verdict.PASSED),
        ]:
            with self.subTest(options=options):
                (self.root / "lakefile.toml").write_text(
                    f'name = "demo"\n{options}\n[[lean_lib]]\nname = "Demo"'
                )
                result = CheckRunner().verify(self.binding(theorem="ok"))
                self.assertEqual(result.verdict, expected, result)

    def test_compiled_module_includes_private_proof_dependencies(self):
        self.source.write_text(
            "module\nprivate axiom bad : True\npublic theorem ok : True := bad"
        )
        result = CheckRunner().verify(self.binding(theorem="ok"))
        self.assertEqual(result.verdict, Verdict.UNPROVEN, result)
        self.assertTrue(result.untrusted_axioms[0].endswith(".bad"))
