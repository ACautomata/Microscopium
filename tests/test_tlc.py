import os
import sys
import time
import unittest
from pathlib import Path
from subprocess import CompletedProcess

from microscopium import (
    CheckOptions,
    CheckResult,
    CheckRunner,
    CounterexampleTrace,
    Verdict,
    TLA,
    check,
)
from microscopium.adapter.tlc import ProcessRunner, TlcChecker
from microscopium.adapter.toolchain import Toolchain

FIXTURES = Path(__file__).parent / "fixtures"


class TestTlc(unittest.TestCase):
    def test_tlc_command_uses_options_and_preserves_extra_arguments(self):
        commands = []

        def run(command, timeout):
            commands.append(command)
            return CompletedProcess(command, 0, (FIXTURES / "pass.out").read_text())

        tools = Toolchain(jar=__file__, probe=lambda: True)
        checker = TlcChecker(toolchain=tools, run=run)
        custom = CheckOptions(4, False, 9, ["-seed", "42", "-gzip"])
        for options in (CheckOptions(), custom):
            checker.check(FIXTURES / "Tiny.tla", FIXTURES / "pass.cfg", options, None)

        default, configured = commands
        self.assertEqual(default[default.index("-workers") + 1], "1")
        self.assertNotIn("-deadlock", default)
        self.assertNotIn("-depth", default)
        self.assertEqual(configured[configured.index("-workers") + 1], "4")
        self.assertIn("-deadlock", configured)
        self.assertEqual(configured[configured.index("-depth") + 1], "9")
        self.assertEqual(configured[-3:], ["-seed", "42", "-gzip"])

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
            if verdict == Verdict.VIOLATED:
                self.assertEqual(result.trace.states, [{"x": "0"}, {"x": "1"}])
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

    @unittest.skipUnless(
        os.getenv("MICROSCOPIUM_INTEGRATION") == "1", "opt-in real TLC"
    )
    def test_default_runner_against_real_tlc(self):
        for name, verdict in [
            ("pass", Verdict.PASSED),
            ("violation", Verdict.VIOLATED),
        ]:

            @check(TLA("fixtures/Tiny.tla", config=f"fixtures/{name}.cfg"))
            def Next(): ...

            [(_, result)] = CheckRunner().verify(Next, force=True).entries
            if result.verdict == Verdict.UNAVAILABLE:
                self.skipTest(result.reason)
            self.assertEqual(result.verdict, verdict, result)

    def test_truncated_trace_retains_violation_and_diagnostic(self):
        output = (FIXTURES / "violation.out").read_text().split("x = 1")[0]

        def run(command, timeout):
            return CompletedProcess(command, 12, output)

        tools = Toolchain(jar=__file__, probe=lambda: True)
        result = TlcChecker(toolchain=tools, run=run).check(
            FIXTURES / "Tiny.tla", FIXTURES / "violation.cfg", CheckOptions(), 30
        )
        self.assertEqual(result.verdict, Verdict.VIOLATED)
        self.assertEqual(result.raw_output, output)
        self.assertIsNone(result.trace)
        self.assertIn("Invariant Zero", result.reason)
        self.assertIn("trace parsing failed", result.reason)

    def test_multiple_variables_round_trip(self):
        result = CheckResult(
            Verdict.VIOLATED,
            trace=CounterexampleTrace([{"x": "0", "queue": '<<"a", "b">>'}]),
        )
        self.assertEqual(CheckResult.from_json(result.to_json()), result)

    def test_incomplete_assignment_discards_entire_trace(self):
        output = "State 1: <Initial predicate>\n/\\ x = 0\n/\\ flag = TRUE\n\nState 2: <Next>\n/\\ x = 1\n"

        def run(command, timeout):
            return CompletedProcess(command, 12, output)

        tools = Toolchain(jar=__file__, probe=lambda: True)
        result = TlcChecker(toolchain=tools, run=run).check(
            FIXTURES / "Tiny.tla", FIXTURES / "violation.cfg", CheckOptions(), 30
        )
        self.assertIsNone(result.trace)
        self.assertIn("trace parsing failed", result.reason)
