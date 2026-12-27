import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from importlib.util import find_spec
from pathlib import Path


@unittest.skipUnless(find_spec("pytest"), "requires the pytest extra")
class PytestPluginTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        (self.root / "unrelated.py").write_text(
            "raise RuntimeError('unexpected import')"
        )
        (self.root / "test_model.py").write_text(
            """from microscopium import TLA, check

@check(TLA("Model.tla", config="large.cfg"))
@check(TLA("Model.tla"))
def advance():
    raise AssertionError("must never execute the bound function")
"""
        )

    def pytest(self, *args):
        return subprocess.run(
            [
                sys.executable,
                "-m",
                "pytest",
                "-p",
                "microscopium.adapter.pytest",
                "-q",
                *args,
            ],
            cwd=self.root,
            env=dict(
                os.environ,
                PYTHONPATH=str(Path(__file__).resolve().parents[1]),
                PYTEST_DISABLE_PLUGIN_AUTOLOAD="1",
                TLACHECK_CACHE_DIR=str(self.root / ".cache"),
            ),
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
        )

    def test_only_generates_unique_items_when_enabled(self):
        disabled = self.pytest("--collect-only")
        self.assertEqual(disabled.returncode, 5, disabled.stdout)
        enabled = self.pytest("--microscopium", "--collect-only")
        self.assertEqual(enabled.returncode, 0, enabled.stdout)
        items = [line for line in enabled.stdout.splitlines() if "::test_tla[" in line]
        self.assertEqual(len(set(items)), 2, enabled.stdout)
        for item in items:
            self.assertIn("test_tla[test_model::advance::Model.tla", item)

    def test_mixed_targets_are_collected_only_in_the_declaring_module(self):
        (self.root / "test_model.py").write_text(
            """from microscopium import Lean, TLA, check

@check(TLA("Model.tla"))
@check(Lean("Model.lean", theorem="Model.advance"))
def advance():
    pass
"""
        )
        (self.root / "test_import.py").write_text("from test_model import advance")
        enabled = self.pytest("--microscopium", "--collect-only")
        self.assertEqual(enabled.returncode, 0, enabled.stdout)
        self.assertIn("2 tests collected", enabled.stdout)
        self.assertIn("test_lean[test_model::advance::Model.lean::Model.advance", enabled.stdout)
        self.assertIn("test_tla[test_model::advance::Model.tla::Model.cfg", enabled.stdout)

    def test_reports_preflight_error_for_each_missing_spec(self):
        result = self.pytest("--microscopium")
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn("2 failed", result.stdout)
        self.assertIn("ERROR: Missing file", result.stdout)
        self.assertIn("Model.tla", result.stdout)

    def test_displays_counterexample_and_runs_remaining_bindings(self):
        (self.root / "Model.tla").write_text("advance == TRUE")
        for name in ("Model.cfg", "large.cfg"):
            (self.root / name).write_text(name)
        (self.root / "conftest.py").write_text(
            """from microscopium import CheckRunner, CheckResult, CounterexampleTrace, Verdict

class ModelChecker:
    def check(self, spec, config, options, timeout):
        if config.name == "large.cfg":
            return CheckResult(Verdict.PASSED)
        return CheckResult(Verdict.VIOLATED, trace=CounterexampleTrace([{"x": "0"}, {"x": "1"}]))

CheckRunner.default_checker = ModelChecker
"""
        )
        result = self.pytest("--microscopium")
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn("1 failed, 1 passed", result.stdout)
        self.assertIn("VIOLATED", result.stdout)
        self.assertIn("1: {'x': '0'}", result.stdout)
        self.assertIn("2: {'x': '1'}", result.stdout)

    @unittest.skipUnless(shutil.which("lean"), "Lean not installed")
    def test_lean_error_includes_diagnostic(self):
        (self.root / "lean-toolchain").write_text("leanprover/lean4:v4.37.1")
        (self.root / "Proof.lean").write_text("theorem bad : True := 1")
        (self.root / "test_model.py").write_text(
            "from microscopium import Lean, check\n"
            "@check(Lean('Proof.lean'))\n"
            "def example(): pass\n"
        )
        result = self.pytest("--microscopium")
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn("4.37.1", result.stdout)
        self.assertIn("expected type is a proposition", result.stdout)

    @unittest.skipUnless(shutil.which("lake"), "Lake not installed")
    def test_checks_module_with_configured_project(self):
        (self.root / "lean-toolchain").write_text("leanprover/lean4:v4.37.1")
        (self.root / "lakefile.toml").write_text(
            'name = "demo"\n[[lean_lib]]\nname = "Demo"'
        )
        (self.root / "Demo.lean").write_text("theorem Demo.ok : True := trivial")
        (self.root / "test_model.py").write_text(
            "from microscopium import Lean, check\n"
            "@check(Lean(project='demo', module='Demo', theorem='Demo.ok'))\n"
            "def example(): pass\n"
        )
        result = self.pytest("--microscopium", "--microscopium-project", f"demo={self.root}")
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertIn("1 passed", result.stdout)
