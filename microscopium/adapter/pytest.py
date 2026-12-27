import pytest

from microscopium import CheckRunner, SpecBinding, SpecRegistry, Verdict


class MicroscopiumPlugin:
    def pytest_addoption(self, parser):
        parser.addoption(
            "--microscopium", action="store_true", help="Check TLA+ and Lean bindings in test modules"
        )

        parser.addoption(
            "--microscopium-project", action="append", default=[], metavar="NAME=ROOT",
            help="Map a Lean project to an absolute root (repeatable)",
        )

    @pytest.hookimpl(wrapper=True)
    def pytest_make_collect_report(self, collector):
        report = yield
        if (
            isinstance(collector, pytest.Module)
            and report.passed
            and collector.config.getoption("--microscopium")
        ):
            registry = SpecRegistry()
            for entry in collector.config.getoption("--microscopium-project"):
                try:
                    registry.runner.add_project(entry)
                except ValueError as error:
                    raise pytest.UsageError(f"--microscopium-project: {error}") from error
            for index, binding in enumerate(registry.collect_module(collector.obj), 1):
                fn = binding.function
                spec = binding.spec.name if binding.spec else "unknown"
                if binding.lean:
                    target = binding.lean.theorem or "whole file"
                else:
                    target = binding.config.name if binding.config else "unknown"
                name = (
                    f"test_{binding.language}[{fn.__module__}::{fn.__qualname__}"
                    f"::{spec}::{target}::{index}]"
                )
                report.result.append(
                    pytest.Function.from_parent(
                        collector,
                        name=name,
                        callobj=self.check_case(registry.runner, binding),
                    )
                )
        return report

    def check_case(self, runner: CheckRunner, binding: SpecBinding):
        def run():
            result = runner.verify(binding)
            if result.verdict != Verdict.PASSED:
                detail = result.reason or result.raw_output
                if result.axioms:
                    detail += f"\nAxioms: {', '.join(result.axioms)}"
                if result.trace and result.trace.states:
                    detail = "\n".join(
                        f"{index}: {state}"
                        for index, state in enumerate(result.trace.states, 1)
                    )
                pytest.fail(f"{result.verdict}: {detail}", pytrace=False)

        return run


plugin = MicroscopiumPlugin()
pytest_addoption = plugin.pytest_addoption
pytest_make_collect_report = plugin.pytest_make_collect_report
