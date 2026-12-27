import json
import os
import signal
import subprocess
import tempfile
import time
from pathlib import Path

from microscopium.spec.binding import SpecBinding
from microscopium.spec.proof import ProofPolicy
from microscopium.spec.result import CheckResult, Verdict


class ToolUnavailable(Exception):
    pass


class LeanProcess:
    def __init__(self, cwd: Path, timeout: float | None):
        self.cwd = cwd
        self.deadline = None if timeout is None else time.monotonic() + timeout

    def run(
        self, *command: str | Path, separate: bool = False
    ) -> subprocess.CompletedProcess:
        try:
            process = subprocess.Popen(
                command,
                cwd=self.cwd,
                text=True,
                encoding="utf-8",
                errors="replace",
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE if separate else subprocess.STDOUT,
                start_new_session=os.name == "posix",
            )
        except OSError as error:
            raise ToolUnavailable(f"{command[0]}: {error}") from error
        with process:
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
                        try:
                            subprocess.run(
                                ["taskkill", "/PID", str(process.pid), "/T", "/F"],
                                capture_output=True,
                                timeout=5,
                            )
                        except (OSError, subprocess.TimeoutExpired):
                            pass
                        if process.poll() is None:
                            process.kill()
                except ProcessLookupError:
                    pass
                raise
            return subprocess.CompletedProcess(
                command, process.returncode, output, diagnostics
            )


class LeanChecker:
    def check(self, binding: SpecBinding, timeout: float | None) -> CheckResult:
        policy = ProofPolicy(binding.lean)
        if error := policy.validate():
            return error
        source = binding.spec
        if not source or not source.is_file():
            return CheckResult(Verdict.ERROR, "Lean file unavailable")
        source = source.resolve()
        if binding.resolved_root or (
            binding.lean and binding.lean.project_root is not None
        ):
            base = Path(binding.function.__code__.co_filename).parent
            root = binding.resolved_root or (base / binding.lean.project_root).resolve()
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
            return self.audit(source, version, process, root, policy)
        except subprocess.TimeoutExpired as error:
            return CheckResult(Verdict.TIMEOUT, str(error), lean_version=version)
        except ToolUnavailable as error:
            return CheckResult(Verdict.UNAVAILABLE, str(error), lean_version=version)
        except (OSError, ValueError, KeyError, TypeError) as error:
            return CheckResult(
                Verdict.ERROR, f"{version or 'Lean'} audit failed: {error}", lean_version=version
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
        policy: ProofPolicy,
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
                config = json.loads(build.stdout)
                if config["name"] == "_unknown":
                    return CheckResult(
                        Verdict.ERROR,
                        f"Unknown Lake module: {source}",
                        build.stderr,
                        lean_version=version,
                    )
                expected = policy.target.module
                if expected and config["name"] != expected:
                    return CheckResult(
                        Verdict.ERROR,
                        f"Expected Lake module {expected}, found {config['name']}",
                        build.stderr,
                        lean_version=version,
                    )
                prefix = ["lake", "env"]
                setup = report.with_name("setup.json")
                diagnostics = build.stderr
                # Audit Lake's actual compiler output. setup-file alone contains
                # server options, which can select an entirely different proof.
                module = report.with_name("target.olean")
                compiled = process.run(
                    "lake", "lean", source, "--", "--json", "-o", module
                )
                diagnostics += compiled.stdout
                if compiled.returncode:
                    if not self.only_unsolved_goals(compiled.stdout):
                        return CheckResult(
                            Verdict.ERROR,
                            diagnostics,
                            diagnostics,
                            lean_version=version,
                        )
                else:
                    parts = [
                        module,
                        module.with_suffix(".olean.server"),
                        module.with_suffix(".olean.private"),
                    ]
                    # Before Lean 4.33, IR occupies slot 1 in a flat array.
                    # Newer setups group the olean parts separately from IR.
                    if int(version.split(".")[1]) < 33:
                        parts.insert(1, module.with_suffix(".ir"))
                        if parts[2].exists() and not parts[1].exists():
                            raise ValueError("Missing IR for split Lean module")
                        artifacts = [str(p) for p in parts if p.exists()]
                    else:
                        artifacts = [[str(p) for p in parts if p.exists()]]
                    config["importArts"][config["name"]] = artifacts
                # Both paths need the project setup. With unsolved goals the
                # audit re-elaborates the source to validate the requested target.
                setup.write_text(json.dumps(config))
            audit = process.run(
                *prefix,
                "lean",
                "--run",
                Path(__file__).with_name("Audit.lean"),
                source,
                report,
                setup,
                *([] if policy.target.theorem is None else [policy.target.theorem]),
            )
            audit.stdout = diagnostics + audit.stdout
            unsolved = audit.returncode == 10 and self.only_unsolved_goals(audit.stdout)
            if (audit.returncode or (root and compiled.returncode)) and not unsolved:
                return CheckResult(
                    Verdict.ERROR,
                    f"{version} audit failed",
                    audit.stdout,
                    lean_version=version,
                )
            data = json.loads(report.read_text())
            if (
                type(data["theorems"]) is not int
                or not isinstance(data["axioms"], list)
                or not all(isinstance(name, str) and name for name in data["axioms"])
            ):
                raise ValueError("Invalid Lean report")
            return policy.assess(
                theorem_count=data["theorems"],
                dependencies=data["axioms"],
                has_placeholder=any(
                    message.get("kind") == "hasSorry"
                    for message in self.messages(audit.stdout)
                ),
                unsolved=unsolved,
                diagnostics=audit.stdout,
                version=version,
            )

    def messages(self, output: str):
        for line in output.splitlines():
            try:
                message = json.loads(line)
            except ValueError:
                continue
            if isinstance(message, dict):
                yield message

    def only_unsolved_goals(self, output: str) -> bool:
        found = False
        for message in self.messages(output):
            if message.get("severity") == "error":
                if message.get("kind") != "Tactic.unsolvedGoals":
                    return False
                found = True
        return found
