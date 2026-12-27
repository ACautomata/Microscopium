"""Run from an environment with the pytest extra installed."""

import os
import shutil
import subprocess
import sys
import sysconfig
import tempfile
import unittest
from pathlib import Path

from microscopium import SuiteResult, Verdict
from microscopium.adapter.toolchain import Toolchain, Unavailable


@unittest.skipUnless(os.getenv("MICROSCOPIUM_INTEGRATION") == "1", "opt-in real TLC")
class InstalledCommandsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        jar = Toolchain().resolve()
        if isinstance(jar, Unavailable):
            raise unittest.SkipTest(jar.reason)
        cls.jar = str(jar)

    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        fixtures = Path(__file__).parent / "fixtures"
        for name in ("Tiny.tla", "pass.cfg", "violation.cfg"):
            shutil.copy(fixtures / name, self.root)
        for scenario in ("pass", "violation"):
            (self.root / f"test_{scenario}.py").write_text(
                f"""from microscopium import TLA, check

@check(TLA("Tiny.tla", config="{scenario}.cfg", operator="Next"))
def advance(x):
    return 1 - x
"""
            )

    def command(self, *args):
        env = dict(os.environ, TLACHECK_CACHE_DIR=str(self.root), TLACHECK_JAR=self.jar)
        for name in ("PYTHONPATH", "PYTEST_DISABLE_PLUGIN_AUTOLOAD", "PYTEST_ADDOPTS"):
            env.pop(name, None)
        return subprocess.run(
            args, cwd=self.root, env=env, text=True, capture_output=True, timeout=90
        )

    def test_console_script_lists_and_checks_real_models(self):
        cli = Path(sysconfig.get_path("scripts")) / "microscopium"
        listing = self.command(cli, "list", "test_pass.py")
        self.assertEqual(listing.returncode, 0, listing.stderr)
        self.assertIn("test_pass.advance", listing.stdout)
        self.assertIn("operator=Next", listing.stdout)
        passed = self.command(cli, "run", "test_pass.py")
        self.assertEqual(passed.returncode, 0, passed.stdout + passed.stderr)
        self.assertIn("PASSED", passed.stdout)
        failed = self.command(cli, "run", "--json", "test_violation.py")
        self.assertEqual(failed.returncode, 1, failed.stderr)
        [(binding, result)] = SuiteResult.from_json(failed.stdout).entries
        self.assertEqual(binding.function, "advance")
        self.assertEqual(result.verdict, Verdict.VIOLATED)
        self.assertEqual(result.trace.states, [{"x": "0"}, {"x": "1"}])

    def test_pytest_autoloads_plugin_and_reports_both_models(self):
        run = self.command(sys.executable, "-m", "pytest", "--microscopium", "-v")
        self.assertEqual(run.returncode, 1, run.stdout + run.stderr)
        for module in ("test_pass", "test_violation"):
            self.assertIn(f"test_tla[{module}::advance::Tiny.tla", run.stdout)
        self.assertIn("1 failed, 1 passed", run.stdout)
        self.assertIn("VIOLATED", run.stdout)
        self.assertIn("2: {'x': '1'}", run.stdout)

    @unittest.skipUnless(shutil.which("lean"), "requires Lean")
    def test_pytest_mixed_bindings_are_opt_in_and_report_proof_dependencies(self):
        (self.root / "lean-toolchain").write_text("leanprover/lean4:v4.37.1")
        (self.root / "Tiny.lean").write_text(
            """namespace Tiny
axiom accepted : True
axiom pending : True
theorem advance : True ∧ True := ⟨accepted, pending⟩
end Tiny
"""
        )
        (self.root / "test_pass.py").write_text(
            """from microscopium import Lean, TLA, check

@check(TLA("Tiny.tla", config="pass.cfg", operator="Next"))
@check(Lean("Tiny.lean", theorem="Tiny.advance", trusted_axioms=("Tiny.accepted",)))
def advance(x):
    return 1 - x
"""
        )
        args = (sys.executable, "-m", "pytest", "-v", "test_pass.py")
        disabled = self.command(*args)
        self.assertEqual(disabled.returncode, 5, disabled.stdout + disabled.stderr)
        run = self.command(*args, "--microscopium")
        self.assertEqual(run.returncode, 1, run.stdout + run.stderr)
        self.assertIn("1 failed, 1 passed", run.stdout)
        self.assertIn("test_lean[test_pass::advance::Tiny.lean::Tiny.advance", run.stdout)
        self.assertIn("test_tla[test_pass::advance::Tiny.tla::pass.cfg", run.stdout)
        self.assertIn("UNPROVEN", run.stdout)
        self.assertIn("Untrusted axioms: Tiny.pending", run.stdout)
        self.assertIn("Axioms: Tiny.accepted, Tiny.pending", run.stdout)
