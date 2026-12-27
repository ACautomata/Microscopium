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

    def run(
        self, *command: str | Path, separate: bool = False
    ) -> subprocess.CompletedProcess:
        with subprocess.Popen(
            command,
            cwd=self.cwd,
            text=True,
            encoding="utf-8",
            errors="replace",
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE if separate else subprocess.STDOUT,
            start_new_session=os.name == "posix",
        ) as process:
            remaining = (
                None if self.deadline is None else self.deadline - time.monotonic()
            )
            try:
                output, diagnostics = process.communicate(timeout=remaining)
            except subprocess.TimeoutExpired:
                try:
                    if os.name == "posix":
                        os.killpg(process.pid, signal.SIGKILL)
                    else:
                        process.kill()
                except ProcessLookupError:
                    pass
                raise
            return subprocess.CompletedProcess(
                command, process.returncode, output, diagnostics
            )


class LeanChecker:
    def check(self, binding: SpecBinding, timeout: float | None) -> CheckResult:
        if "sorryAx" in binding.lean.trusted_axioms:
            return CheckResult(Verdict.ERROR, "sorryAx cannot be trusted")
        source = binding.spec
        if not source or not source.is_file():
            return CheckResult(Verdict.ERROR, "Lean file unavailable")
        source = source.resolve()
        if binding.lean and binding.lean.project_root is not None:
            base = Path(binding.function.__code__.co_filename).parent
            root = (base / binding.lean.project_root).resolve()
            if root not in source.parents or not self.is_project(root):
                return CheckResult(Verdict.ERROR, f"Invalid Lake project_root: {root}")
        else:
            root = next(
                (path for path in source.parents if self.is_project(path)), None
            )
        process = LeanProcess(root or source.parent, timeout)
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
            return self.audit(source, version, process, root, binding.lean)
        except subprocess.TimeoutExpired as error:
            return CheckResult(Verdict.TIMEOUT, str(error), lean_version=version)
        except OSError as error:
            return CheckResult(
                Verdict.UNAVAILABLE
                if not version or error.filename == "lake"
                else Verdict.ERROR,
                str(error),
                lean_version=version,
            )
        except (ValueError, KeyError, TypeError) as error:
            return CheckResult(
                Verdict.ERROR, f"Lean audit failed: {error}", lean_version=version
            )

    def is_project(self, path: Path) -> bool:
        return any(
            (path / name).is_file() for name in ("lakefile.lean", "lakefile.toml")
        )

    def audit(
        self,
        source: Path,
        version: str,
        process: LeanProcess,
        root: Path | None,
        spec: Lean,
    ) -> CheckResult:
        with tempfile.TemporaryDirectory() as directory:
            report = Path(directory) / "audit.json"
            prefix = []
            setup = ""
            diagnostics = ""
            if root:
                build = process.run("lake", "setup-file", source, separate=True)
                if build.returncode:
                    output = build.stderr + build.stdout
                    return CheckResult(
                        Verdict.ERROR, output, output, lean_version=version
                    )
                if json.loads(build.stdout)["name"] == "_unknown":
                    return CheckResult(
                        Verdict.ERROR,
                        f"Unknown Lake module: {source}",
                        build.stderr,
                        lean_version=version,
                    )
                setup = report.with_name("setup.json")
                setup.write_text(build.stdout)
                diagnostics = build.stderr
                # setup-file supplies server options. Lake also passes compiler-only
                # arguments (moreLeanArgs) when checking the target itself.
                compiled = process.run("lake", "lean", source, "--", "--json")
                diagnostics += compiled.stdout
                if compiled.returncode:
                    verdict = (
                        Verdict.UNPROVEN
                        if self.only_unsolved_goals(compiled.stdout)
                        else Verdict.ERROR
                    )
                    return CheckResult(
                        verdict, diagnostics, diagnostics, lean_version=version
                    )
                prefix = ["lake", "env"]
            audit = process.run(
                *prefix,
                "lean",
                "--run",
                Path(__file__).with_name("Audit.lean"),
                source,
                report,
                setup,
                *([] if spec.theorem is None else [spec.theorem]),
            )
            audit.stdout = diagnostics + audit.stdout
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
