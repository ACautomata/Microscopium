import os
import unittest
from pathlib import Path
from subprocess import CompletedProcess
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from microscopium import (
    CheckOptions,
    CheckResult,
    CheckRunner,
    SpecRegistry,
    Verdict,
    TLA,
    check,
)
from microscopium.adapter.cache import FileCache
from microscopium.adapter.tlc import TlcChecker
from microscopium.adapter.toolchain import Toolchain


class Resolver:
    def __init__(self, path):
        self.path = path

    def resolve(self):
        return self.path


class TestCache(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.spec = self.root / "Tiny.tla"
        self.config = self.root / "Tiny.cfg"
        self.spec.write_text("Next == TRUE")
        self.config.write_text("NEXT Next")
        self.jar = self.root / "custom.jar"
        self.jar.write_bytes(b"one")
        self.checker = Mock()
        self.checker.check.return_value = CheckResult(Verdict.PASSED)

        @check(TLA(self.spec))
        def Next(): ...

        self.fn = Next
        (self.binding,) = SpecRegistry().collect(Next)

    def runner(self):
        return CheckRunner(self.checker, cache=FileCache(self.root, jar=self.jar))

    def test_completed_result_is_shared_across_runners(self):
        first = self.runner().verify(self.binding)
        self.assertEqual(first.verdict, Verdict.PASSED)
        self.assertEqual(self.runner().verify(self.binding), first)
        self.checker.check.assert_called_once()

    def test_changes_to_inputs_and_overridden_jar_invalidate_results(self):
        runner = self.runner()
        runner.verify(self.binding)
        self.spec.write_text("Next == FALSE")
        runner.verify(self.binding)
        self.config.write_text("NEXT Other")
        runner.verify(self.binding)
        self.jar.write_bytes(b"two")
        runner.verify(self.binding)
        for option in [
            dict(workers=2),
            dict(check_deadlock=False),
            dict(depth=3),
            dict(extra_args=["-gzip"]),
        ]:

            @check(TLA(self.spec, options=CheckOptions(**option)))
            def Next(): ...

            runner.verify(Next)
        self.assertEqual(self.checker.check.call_count, 8)

    def test_force_skips_cache_for_suites_and_individual_checks(self):
        registry = SpecRegistry(self.checker, cache=FileCache(self.root, jar=self.jar))
        registry.collect(self.fn)
        registry.run_all()
        registry.run_all()
        registry.run_all(force=True)
        self.runner().verify(self.binding, force=True)
        self.assertEqual(self.checker.check.call_count, 3)

    def test_unfinished_runs_are_retried_and_completed_errors_cached(self):
        self.checker.check.side_effect = [
            CheckResult(Verdict.TIMEOUT),
            CheckResult(Verdict.UNAVAILABLE),
            CheckResult(Verdict.ERROR, reason="syntax error"),
        ]
        runner = self.runner()
        for verdict in (
            Verdict.TIMEOUT,
            Verdict.UNAVAILABLE,
            Verdict.ERROR,
            Verdict.ERROR,
        ):
            self.assertEqual(runner.verify(self.binding).verdict, verdict)
        self.assertEqual(self.checker.check.call_count, 3)

    def test_corrupt_entry_is_repaired(self):
        runner = self.runner()
        result = runner.verify(self.binding)
        (entry,) = self.root.rglob("*.json")
        for damage in (b"{", b"null", b'{"verdict":"VIOLATED"}'):
            entry.write_bytes(damage)
            self.assertEqual(runner.verify(self.binding), result)
            self.assertEqual(runner.verify(self.binding), result)
        self.assertEqual(self.checker.check.call_count, 4)

    def test_cache_io_failure_does_not_mask_a_result(self):
        runner = CheckRunner(self.checker, cache=FileCache(self.spec, jar=self.jar))
        self.assertEqual(runner.verify(self.binding).verdict, Verdict.PASSED)
        self.jar.unlink()
        self.checker.check.return_value = CheckResult(Verdict.UNAVAILABLE)
        self.assertEqual(runner.verify(self.binding).verdict, Verdict.UNAVAILABLE)

    def test_default_cache_respects_environment_and_isolates_injected_checkers(self):
        with (
            patch.dict(
                os.environ,
                TLACHECK_CACHE_DIR=str(self.root),
                TLACHECK_JAR=str(self.jar),
            ),
            patch.object(CheckRunner, "default_checker", return_value=self.checker),
        ):
            CheckRunner().verify(self.binding)
            CheckRunner().verify(self.binding)
            self.checker.check.assert_called_once()
            self.jar.write_bytes(b"updated")
            CheckRunner().verify(self.binding)
            self.assertEqual(self.checker.check.call_count, 2)
            injected = Mock()
            injected.check.return_value = CheckResult(Verdict.VIOLATED)
            self.assertEqual(
                CheckRunner(injected).verify(self.binding).verdict, Verdict.VIOLATED
            )

    def test_operator_validation_precedes_lookup_and_never_poisons_results(self):
        runner = self.runner()

        @check(TLA(self.spec))
        def Missing(): ...

        (missing,) = SpecRegistry().collect(Missing)

        self.assertEqual(runner.verify(missing).verdict, Verdict.ERROR)
        self.assertEqual(runner.verify(self.binding).verdict, Verdict.PASSED)
        self.assertEqual(runner.verify(missing).verdict, Verdict.ERROR)
        self.checker.check.assert_called_once()

    def test_cache_tracks_jar_selected_only_by_checker(self):
        run = Mock(
            return_value=CompletedProcess(
                [], 0, "Model checking completed. No error has been found."
            )
        )
        probe = Mock(return_value=True)
        tools = Toolchain(jar=self.jar, probe=probe)
        runner = CheckRunner(
            TlcChecker(toolchain=tools, run=run), cache=FileCache(self.root)
        )
        runner.verify(self.binding)
        runner.verify(self.binding)
        self.assertEqual(run.call_count, 1)
        self.jar.write_bytes(b"two")
        runner.verify(self.binding)
        self.assertEqual(run.call_count, 2)
        self.assertEqual(probe.call_count, 3)

    def test_java_startup_failure_is_retried(self):

        run = Mock(
            side_effect=[
                CompletedProcess(
                    [], 1, "Error: Could not find or load main class tlc2.TLC"
                ),
                CompletedProcess(
                    [], 0, "Model checking completed. No error has been found."
                ),
            ]
        )
        runner = CheckRunner(
            TlcChecker(toolchain=Resolver(self.jar), run=run),
            cache=FileCache(self.root),
        )
        self.assertEqual(runner.verify(self.binding).verdict, Verdict.UNAVAILABLE)
        self.assertEqual(runner.verify(self.binding).verdict, Verdict.PASSED)

    def test_operator_inside_nested_comment_never_reaches_checker(self):
        self.spec.write_text('Label == "(*"\n(* (* nested *)\nNext == TRUE\n*)')
        self.assertEqual(self.runner().verify(self.binding).verdict, Verdict.ERROR)
        self.checker.check.assert_not_called()
