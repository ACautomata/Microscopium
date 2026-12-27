import json
import os
import signal
import subprocess
import tempfile
import time
from pathlib import Path

from microscopium.spec.binding import Lean, SpecBinding
from microscopium.spec.result import CheckResult, Verdict


class LeanProcess:
    def __init__(self, cwd: Path, timeout: float | None):
        self.cwd = cwd
        self.deadline = None if timeout is None else time.monotonic() + timeout

    def run(self, *command: str | Path) -> subprocess.CompletedProcess:
        with subprocess.Popen(
            command,
            cwd=self.cwd,
            text=True,
            encoding="utf-8",
            errors="replace",
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            start_new_session=os.name == "posix",
        ) as process:
            remaining = (
                None if self.deadline is None else self.deadline - time.monotonic()
            )
            try:
                output, _ = process.communicate(timeout=remaining)
            except subprocess.TimeoutExpired:
                try:
                    if os.name == "posix":
                        os.killpg(process.pid, signal.SIGKILL)
                    else:
                        process.kill()
                except ProcessLookupError:
                    pass
                raise
            return subprocess.CompletedProcess(command, process.returncode, output)


class LeanChecker:
    def check(self, binding: SpecBinding, timeout: float | None) -> CheckResult:
        if "sorryAx" in binding.lean.trusted_axioms:
            return CheckResult(Verdict.ERROR, "sorryAx cannot be trusted")
        source = binding.spec
        if not source or not source.is_file():
            return CheckResult(Verdict.ERROR, "Lean file unavailable")
        source = source.absolute()
        process = LeanProcess(source.parent, timeout)
        version = None
        try:
            probe = process.run("lean", "--version")
            version = next(
                (
                    line
                    for line in probe.stdout.splitlines()
                    if line.startswith("Lean (version 4.")
                ),
                None,
            )
            if probe.returncode or not version:
                return CheckResult(
                    Verdict.UNAVAILABLE, probe.stdout or "Lean 4 unavailable"
                )
            return self.audit(source, version, process, binding.lean)
        except subprocess.TimeoutExpired as error:
            return CheckResult(Verdict.TIMEOUT, str(error), lean_version=version)
        except OSError as error:
            return CheckResult(
                Verdict.ERROR if version else Verdict.UNAVAILABLE,
                str(error),
                lean_version=version,
            )
        except (ValueError, KeyError, TypeError) as error:
            return CheckResult(
                Verdict.ERROR, f"Lean audit failed: {error}", lean_version=version
            )

    def audit(
        self, source: Path, version: str, process: LeanProcess, spec: Lean
    ) -> CheckResult:
        with tempfile.TemporaryDirectory() as directory:
            report = Path(directory) / "audit.json"
            audit = process.run(
                "lean",
                "--run",
                Path(__file__).with_name("Audit.lean"),
                source,
                report,
                *([] if spec.theorem is None else [spec.theorem]),
            )
            if audit.returncode:
                verdict = Verdict.ERROR
                if audit.returncode == 10 and self.only_unsolved_goals(audit.stdout):
                    verdict = Verdict.UNPROVEN
                return CheckResult(
                    verdict, audit.stdout, audit.stdout, lean_version=version
                )
            data = json.loads(report.read_text())
            if (
                type(data["theorems"]) is not int
                or not isinstance(data["axioms"], list)
                or not all(isinstance(name, str) and name for name in data["axioms"])
            ):
                raise ValueError("Invalid Lean report")
            if data["theorems"] < 1:
                return CheckResult(
                    Verdict.ERROR,
                    "No local theorem"
                    if spec.theorem is None
                    else f"No local theorem named {spec.theorem!r}",
                    audit.stdout,
                    lean_version=version,
                )
            axioms = sorted(data["axioms"])
            unknown = sorted(
                set(axioms)
                - {"propext", "Classical.choice", "Quot.sound"}
                - set(spec.trusted_axioms)
            )
            return CheckResult(
                Verdict.UNPROVEN if unknown else Verdict.PASSED,
                reason=f"Untrusted axioms: {', '.join(unknown)}" if unknown else None,
                raw_output=audit.stdout,
                lean_version=version.strip(),
                axioms=axioms,
                untrusted_axioms=unknown,
            )

    def only_unsolved_goals(self, output: str) -> bool:
        found = False
        for line in output.splitlines():
            try:
                message = json.loads(line)
            except ValueError:
                continue
            if isinstance(message, dict) and message.get("severity") == "error":
                if message.get("kind") != "Tactic.unsolvedGoals":
                    return False
                found = True
        return found
