import os
import re
import signal
import subprocess
from collections.abc import Callable
from pathlib import Path
from tempfile import TemporaryDirectory

from tlacheck.adapter.toolchain import Toolchain, Unavailable
from tlacheck.spec import CheckOptions, CheckResult, CounterexampleTrace, Verdict


class ProcessRunner:
    def __call__(
        self, command: list[str], timeout: float | None
    ) -> subprocess.CompletedProcess:
        with subprocess.Popen(
            command,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            start_new_session=os.name == "posix",
            encoding="utf-8",
            errors="replace",
        ) as process:
            try:
                output, _ = process.communicate(timeout=timeout)
            except subprocess.TimeoutExpired as error:
                if os.name == "posix":
                    try:
                        os.killpg(process.pid, signal.SIGKILL)
                    except ProcessLookupError:
                        pass
                else:
                    subprocess.run(
                        ["taskkill", "/PID", str(process.pid), "/T", "/F"],
                        capture_output=True,
                    )
                    process.kill()
                error.output, _ = process.communicate()
                raise
            return subprocess.CompletedProcess(command, process.returncode, output)


class TlcChecker:
    def __init__(
        self, *, toolchain: Toolchain | None = None, run: Callable | None = None
    ):
        self.toolchain = toolchain or Toolchain()
        self.run = run or ProcessRunner()

    def check(
        self, spec: Path, config: Path, options: CheckOptions, timeout: float | None
    ) -> CheckResult:
        jar = self.toolchain.resolve()
        if isinstance(jar, Unavailable):
            return CheckResult(Verdict.UNAVAILABLE, reason=jar.reason)
        command = [
            "java",
            "-XX:+UseParallelGC",
            "-cp",
            str(jar),
            "tlc2.TLC",
            "-noGenerateSpecTE",
            "-workers",
            str(options.workers),
            "-config",
            str(config.absolute()),
        ]
        if not options.check_deadlock:
            command.append("-deadlock")
        if options.depth is not None:
            command.extend(["-depth", str(options.depth)])
        try:
            with TemporaryDirectory() as metadir:
                command.extend(
                    ["-metadir", metadir, str(spec.absolute()), *options.extra_args]
                )
                process = self.run(command, timeout)
        except subprocess.TimeoutExpired as error:
            return CheckResult(
                Verdict.TIMEOUT,
                reason=f"TLC exceeded {timeout} seconds",
                raw_output=error.output or "",
            )
        output = process.stdout
        code = process.returncode
        if code == 0 and "Model checking completed. No error has been found." in output:
            return CheckResult(Verdict.PASSED, raw_output=output)
        # TLC 1.8.0 tlc2.output.EC.ExitStatus: deadlock, safety, liveness.
        verdict = Verdict.VIOLATED if code in (11, 12, 13) else Verdict.ERROR
        reason = next(
            (line for line in output.splitlines() if line.startswith("Error:")),
            f"Unexpected TLC output (exit {code})",
        )
        trace = None
        if verdict == Verdict.VIOLATED:
            trace = self._trace(output)
            if trace is None:
                reason += " (counterexample trace parsing failed)"
        return CheckResult(verdict, reason=reason, raw_output=output, trace=trace)

    @staticmethod
    def _trace(output: str) -> CounterexampleTrace | None:
        states = []
        lines = iter(output.splitlines())
        for line in lines:
            if not line.startswith("State "):
                continue
            if not line.startswith(f"State {len(states) + 1}:"):
                return None
            state = {}
            for assignment in lines:
                if not assignment.strip():
                    break
                match = re.fullmatch(r"(?:/\\\s+)?(\w+)\s*=\s*(.+)", assignment)
                if not match or match[1] in state or not match[2].strip():
                    return None
                state[match[1]] = match[2]
            if not state or (states and state.keys() != states[0].keys()):
                return None
            states.append(state)
        return CounterexampleTrace(states) if states else None
