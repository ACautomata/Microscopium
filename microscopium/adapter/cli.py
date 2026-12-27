import argparse
import json
import sys
from pathlib import Path
from contextlib import redirect_stdout

from microscopium import BindingInfo, Evidence, Manifest, SpecRegistry, Verdict


class CommandLine:
    def __init__(self):
        self.parser = argparse.ArgumentParser(prog="microscopium")
        commands = self.parser.add_subparsers(dest="command", required=True)
        diff = commands.add_parser("diff", help="Compare two Lean relation manifests")
        diff.add_argument("before", type=Path)
        diff.add_argument("after", type=Path)
        listing = commands.add_parser("list", help="List discovered spec bindings")
        run = commands.add_parser("run", help="Check discovered specs")
        run.add_argument("--json", action="store_true", help="Emit a JSON suite result")
        run.add_argument(
            "--evidence", type=Path, help="JSON test evidence keyed by test ID"
        )
        run.add_argument("--no-cache", action="store_true", help="Force fresh checks")
        manifest = commands.add_parser(
            "manifest", help="Emit a Lean relation manifest as JSON"
        )
        manifest.add_argument(
            "--strict",
            action="store_true",
            help="Require nonempty coverage, sources and passing test evidence",
        )
        manifest.add_argument(
            "--require", action="append", default=[], metavar="RELATION_ID"
        )
        manifest.add_argument(
            "--require-function", action="append", default=[], metavar="MODULE.FUNCTION"
        )
        manifest.add_argument("--evidence", type=Path)
        for command in (run, manifest):
            command.add_argument(
                "--project",
                action="append",
                default=[],
                metavar="NAME=ROOT",
                help="Map a logical Lean project to its absolute Lake root (repeatable)",
            )
        for command in (listing, run, manifest):
            command.add_argument(
                "--language",
                action="append",
                choices=("tla", "lean"),
                help="Select a language (repeatable)",
            )
            command.add_argument(
                "--exclude",
                action="append",
                default=[],
                metavar="GLOB",
                help="Skip matching paths or components (repeatable)",
            )
            command.add_argument(
                "targets",
                nargs="*",
                default=["."],
                help="Module, package, Python file or directory",
            )

    def execute(self) -> int:
        args = self.parser.parse_args()
        if args.command == "diff":
            try:
                before = Manifest.from_json(args.before.read_text())
                after = Manifest.from_json(args.after.read_text())
                print(json.dumps(before.diff(after), sort_keys=True))
            except (OSError, ValueError) as error:
                self.parser.error(f"cannot compare manifests: {error}")
            return 0
        registry = SpecRegistry()
        for entry in getattr(args, "project", []):
            name, _, root = entry.partition("=")
            if not name or not Path(root).is_absolute():
                self.parser.error("--project requires NAME=/absolute/root")
            if name in registry.runner.projects:
                self.parser.error(f"Duplicate Lean project: {name}")
            registry.runner.projects[name] = Path(root)
        try:
            with redirect_stdout(sys.stderr):
                for target in args.targets:
                    registry.collect(target, exclude=args.exclude)
        except Exception as error:
            self.parser.error(f"cannot collect {target!r}: {error}")

        bindings = [
            binding
            for binding in registry.bindings
            if not args.language or binding.language in args.language
        ]
        if args.command == "manifest":
            try:
                evidence = (
                    Evidence.from_json(args.evidence.read_text())
                    if args.evidence
                    else {}
                )
                result = Manifest.build(
                    bindings,
                    projects=registry.runner.projects,
                    strict=args.strict,
                    required=args.require,
                    required_functions=args.require_function,
                    evidence=evidence,
                )
            except (OSError, ValueError) as error:
                self.parser.error(str(error))
            print(result.to_json())
            return 0 if result.passed else 1

        if not bindings and not getattr(args, "json", False):
            print("0 bindings")
            return 0

        if args.command == "run":
            if args.evidence:
                try:
                    registry.runner.evidence = Evidence.parse(args.evidence.read_text())
                except (OSError, ValueError) as error:
                    self.parser.error(f"cannot load evidence: {error}")
            suite = registry.runner.verify_all(bindings, force=args.no_cache)
            if args.json:
                print(suite.to_json())
            else:
                for info, result in suite.entries:
                    print(result.verdict, self.describe(info))
                    for key, test in info.tests.items():
                        print(key, test["status"], test.get("reason", ""))
                    if result.reason:
                        print(result.reason)
                    if info.language == "lean":
                        if result.raw_output and result.raw_output != result.reason:
                            print(result.raw_output.rstrip())
                        if result.lean_version:
                            print(result.lean_version)
                        if result.axioms:
                            print("Axioms:", ", ".join(result.axioms))
                    if result.trace:
                        for index, state in enumerate(result.trace.states, 1):
                            print(
                                f"State {index}:",
                                ", ".join(
                                    f"{key} = {value}" for key, value in state.items()
                                ),
                            )
                    elif result.verdict == Verdict.VIOLATED:
                        print(result.raw_output)
            if args.evidence and not suite.tests_passed:
                return 1
            verdicts = {result.verdict for _, result in suite.entries}
            if verdicts & {
                Verdict.UNPROVEN,
                Verdict.VIOLATED,
                Verdict.ERROR,
                Verdict.TIMEOUT,
            }:
                return 1
            return 3 if Verdict.UNAVAILABLE in verdicts else 0

        for binding in bindings:
            print(self.describe(BindingInfo.capture(binding)))
        return 0

    def describe(self, info: BindingInfo) -> str:
        if info.language == "lean":
            target = f" theorem={info.theorem}" if info.theorem is not None else ""
            source = f"{info.project}:{info.lean_module}" if info.project else info.spec
            return f"{info.module}.{info.function} lean {source}{target}"
        return f"{info.module}.{info.function} tla {info.spec} ({info.config}) operator={info.operator}"


def main() -> int:
    return CommandLine().execute()


if __name__ == "__main__":
    sys.exit(main())
