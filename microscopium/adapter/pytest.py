import pytest

from microscopium import CheckRunner, SpecBinding, SpecRegistry, Verdict


class TlaPlugin:
    def pytest_addoption(self, parser):
        parser.addoption(
            "--microscopium", action="store_true", help="Check TLA+ bindings in test modules"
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
            for index, binding in enumerate(registry.collect_module(collector.obj), 1):
                fn = binding.function
                spec = binding.spec.name if binding.spec else "unknown"
                name = f"test_tla[{fn.__module__}::{fn.__qualname__}::{spec}::{index}]"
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
                if result.trace and result.trace.states:
                    detail = "\n".join(
                        f"{index}: {state}"
                        for index, state in enumerate(result.trace.states, 1)
                    )
                pytest.fail(f"{result.verdict}: {detail}", pytrace=False)

        return run


plugin = TlaPlugin()
pytest_addoption = plugin.pytest_addoption
pytest_make_collect_report = plugin.pytest_make_collect_report
