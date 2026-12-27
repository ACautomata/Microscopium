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
