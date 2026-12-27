import os
import sys
import time
import unittest
from pathlib import Path
from subprocess import CompletedProcess

from tlacheck import CheckOptions, CheckRunner, Verdict, check
from tlacheck.adapter.tlc import ProcessRunner, TlcChecker
from tlacheck.adapter.toolchain import Toolchain

FIXTURES = Path(__file__).parent / "fixtures"


class TestTlc(unittest.TestCase):
    def test_captured_tlc_runs(self):
        for name, code, verdict in [
            ("pass", 0, Verdict.PASSED),
            ("violation", 12, Verdict.VIOLATED),
            ("error", 151, Verdict.ERROR),
        ]:
            output = (FIXTURES / f"{name}.out").read_text()

            def run(command, timeout):
                return CompletedProcess(command, code, output)

            tools = Toolchain(jar=__file__, probe=lambda: True)
            checker = TlcChecker(toolchain=tools, run=run)
            result = checker.check(
                FIXTURES / "Tiny.tla", FIXTURES / f"{name}.cfg", CheckOptions(), 30
            )
            self.assertEqual(result.verdict, verdict)
            self.assertEqual(result.raw_output, output)
            if code:
                self.assertTrue(result.reason)

    def test_toolchain_failure_returns_instructions(self):
        tools = Toolchain(probe=lambda: False)
        result = TlcChecker(toolchain=tools).check(
            FIXTURES / "Tiny.tla", FIXTURES / "pass.cfg", CheckOptions(), 30
        )
        self.assertEqual(result.verdict, Verdict.UNAVAILABLE)
        self.assertIn("tla2tools.jar", result.reason)

    @unittest.skipUnless(os.name == "posix", "POSIX process group")
    def test_timeout_kills_descendants_holding_output_pipe(self):
        def run(command, timeout):
            child = "import time; print('ready', flush=True); time.sleep(5)"
            parent = (
                "import subprocess, sys; "
                f"subprocess.run([sys.executable, '-c', {child!r}])"
            )
            return ProcessRunner()([sys.executable, "-c", parent], timeout)

        tools = Toolchain(jar=__file__, probe=lambda: True)
        start = time.monotonic()
        result = TlcChecker(toolchain=tools, run=run).check(
            FIXTURES / "Tiny.tla", FIXTURES / "pass.cfg", CheckOptions(), 1
        )
        self.assertEqual(result.verdict, Verdict.TIMEOUT)
        self.assertIn("ready", result.raw_output)
        self.assertLess(time.monotonic() - start, 4)

    @unittest.skipUnless(os.getenv("TLACHECK_INTEGRATION") == "1", "opt-in real TLC")
    def test_default_runner_against_real_tlc(self):
        for name, verdict in [
            ("pass", Verdict.PASSED),
            ("violation", Verdict.VIOLATED),
        ]:

            @check(spec="fixtures/Tiny.tla", config=f"fixtures/{name}.cfg")
            def Next(): ...

            result = CheckRunner().verify(Next)
            if result.verdict == Verdict.UNAVAILABLE:
                self.skipTest(result.reason)
            self.assertEqual(result.verdict, verdict, result)
