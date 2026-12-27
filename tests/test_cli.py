import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from microscopium import SuiteResult, Verdict


class CliTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.pkg = self.root / "sample"
        self.pkg.mkdir()
        (self.pkg / "__init__.py").touch()
        (self.pkg / "model.py").write_text(
            """from microscopium import TLA, check
print("loading model")
@check(TLA("Model.tla", operator="Step"))
def advance(): pass
"""
        )

    def cli(self, *args):
        return subprocess.run(
            [sys.executable, "-P", "-m", "microscopium.adapter.cli", *args],
            cwd=self.root,
            env=dict(
                os.environ,
                PYTHONPATH=str(Path(__file__).resolve().parents[1]),
                TLACHECK_CACHE_DIR=str(self.root / "cache"),
                TLACHECK_JAR=str(self.root / "tools.jar"),
                PATH=str(self.root),
            ),
            text=True,
            capture_output=True,
        )

    def test_list_targets(self):
        for targets in (
            (),
            ("sample.model",),
            ("sample",),
            ("sample/model.py",),
            (".",),
        ):
            with self.subTest(targets=targets):
                proc = self.cli("list", *targets)
                self.assertEqual(proc.returncode, 0, proc.stderr)
                for name in ("sample.model.advance", "Model.tla", "Step"):
                    self.assertIn(name, proc.stdout)

    def test_json_is_clean_despite_import_output_and_reports_missing_spec(self):
        proc = self.cli("run", "--json")
        self.assertEqual(proc.returncode, 1, proc.stderr)
        [(binding, result)] = SuiteResult.from_json(proc.stdout).entries
        self.assertEqual(binding.operator, "Step")
        self.assertEqual(result.verdict, Verdict.ERROR)
        self.assertIn("Model.tla", result.reason)

    def test_unavailable_and_failure_priority(self):
        (self.pkg / "Model.tla").write_text("Step == TRUE")
        (self.pkg / "Model.cfg").touch()
        proc = self.cli("run")
        self.assertEqual(proc.returncode, 3, proc.stderr)
        self.assertIn("UNAVAILABLE", proc.stdout)
        (self.root / "broken.py").write_text(
            "from microscopium import TLA, check\n@check(TLA())\ndef missing(): pass"
        )
        mixed = self.cli("run")
        self.assertEqual(mixed.returncode, 1, mixed.stderr)
        self.assertIn("ERROR", mixed.stdout)
        self.assertIn("UNAVAILABLE", mixed.stdout)

    def test_exclusion_can_leave_an_empty_suite(self):
        proc = self.cli("run", "--exclude", "model.py", "--json")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(SuiteResult.from_json(proc.stdout).entries, [])

    def test_unknown_target_reports_usage_error(self):
        proc = self.cli("run", "missing_module")
        self.assertEqual(proc.returncode, 2)
        self.assertIn("missing_module", proc.stderr)
        self.assertNotIn("Traceback", proc.stderr)

    def test_no_cache_reruns_and_prints_counterexample(self):
        (self.pkg / "Model.tla").write_text("Step == TRUE")
        (self.pkg / "Model.cfg").touch()
        (self.root / "tools.jar").touch()
        java = self.root / "java"
        fixtures = Path(__file__).resolve().parent / "fixtures"
        java.write_text(f"""#!/bin/sh
if [ "$1" = "-version" ]; then exit 0; fi
/bin/cat "{fixtures}/pass.out"
""")
        java.chmod(0o755)
        passed = self.cli("run")
        self.assertEqual(passed.returncode, 0, passed.stdout)
        self.assertIn("PASSED", passed.stdout)
        java.write_text(f"""#!/bin/sh
if [ "$1" = "-version" ]; then exit 0; fi
/bin/cat "{fixtures}/violation.out"
exit 12
""")
        self.assertEqual(self.cli("run").returncode, 0)
        violated = self.cli("run", "--no-cache")
        self.assertEqual(violated.returncode, 1, violated.stderr)
        self.assertIn("VIOLATED", violated.stdout)
        self.assertIn("x = 1", violated.stdout)

    def test_dotted_package_scans_submodules(self):
        nested = self.pkg / "nested"
        nested.mkdir()
        (nested / "__init__.py").touch()
        (self.pkg / "model.py").rename(nested / "model.py")
        proc = self.cli("list", "sample.nested")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("sample.nested.model.advance", proc.stdout)

    def test_language_filters_are_repeatable_and_empty_suites_are_explicit(self):
        for command in ("list", "run"):
            empty = self.cli(command, "--language", "lean")
            self.assertEqual(empty.returncode, 0, empty.stderr)
            self.assertIn("0 bindings", empty.stdout)
            self.assertNotIn("Model.tla", empty.stdout)
        model = self.pkg / "model.py"
        model.write_text(
            "from microscopium import Lean\n"
            + model.read_text().replace(
                "@check(TLA", '@check(Lean("A.lean"))\n@check(TLA'
            )
        )
        listing = self.cli("list", "--language", "lean")
        self.assertEqual(listing.returncode, 0, listing.stderr)
        self.assertIn("lean", listing.stdout)
        self.assertNotIn("Model.tla", listing.stdout)
        both = self.cli("run", "--language", "lean", "--language", "tla", "--json")
        self.assertEqual(both.returncode, 1, both.stderr)
        self.assertEqual(
            [info.language for info, _ in SuiteResult.from_json(both.stdout).entries],
            ["tla", "lean"],
        )
        self.assertEqual(self.cli("list", "--language", "bad").returncode, 2)

    def test_proof_failure_and_timeout_override_unavailable(self):
        (self.pkg / "Model.tla").write_text("Step == TRUE")
        (self.pkg / "Model.cfg").touch()
        (self.pkg / "A.lean").touch()
        lean = self.root / "lean"
        lean.write_text("""#!/bin/sh
echo invoked >> "$0.log"
if [ "$1" = "--version" ]; then
  echo 'Lean (version 4.37.1, test)'
  exit 0
fi
echo '{"theorems":1,"axioms":["sorryAx"]}' > "$4"
echo '{"severity":"error","kind":"Tactic.unsolvedGoals"}'
exit 10
""")
        lean.chmod(0o755)
        model = self.pkg / "model.py"
        source = model.read_text()
        for timeout, verdict in ((None, "UNPROVEN"), (0, "TIMEOUT")):
            model.write_text(
                "from microscopium import Lean\n"
                + source.replace(
                    "@check(TLA",
                    f'@check(Lean("A.lean", theorem="A.goal"), timeout={timeout})\n@check(TLA',
                )
            )
            listing = self.cli("list")
            self.assertIn("A.goal", listing.stdout)
            if timeout is None:
                self.assertFalse((self.root / "lean.log").exists())
            mixed = self.cli("run")
            self.assertEqual(mixed.returncode, 1, mixed.stdout)
            self.assertIn("UNAVAILABLE", mixed.stdout)
            self.assertIn(verdict, mixed.stdout)
