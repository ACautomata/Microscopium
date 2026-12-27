from collections.abc import Callable
from pathlib import Path
from typing import Protocol

from microscopium.spec.binding import CheckOptions, SpecBinding
from microscopium.spec.result import CheckResult, Verdict


class Checker(Protocol):
    def check(
        self, spec: Path, config: Path, options: CheckOptions, timeout: float | None
    ) -> CheckResult: ...


class ResultCache(Protocol):
    def key(
        self,
        spec: Path,
        config: Path,
        options: CheckOptions,
        *,
        identity: str | None = None,
    ) -> str: ...

    def read(self, key: str) -> CheckResult | None: ...

    def write(self, key: str, result: CheckResult) -> None: ...


class Preflight(Protocol):
    def validate(self, spec: Path, config: Path, operator: str) -> str | None: ...


class ProofChecker(Protocol):
    def check(self, binding: SpecBinding, timeout: float | None) -> CheckResult: ...


class CheckRunner:
    default_proof_checker: Callable[[], ProofChecker]
    default_preflight: Callable[[], Preflight]
    default_checker: Callable[[], Checker]

    default_cache: Callable[[], ResultCache]

    def __init__(
        self,
        checker: Checker | None = None,
        *,
        cache: ResultCache | None = None,
        preflight: Preflight | None = None,
    ):
        self.preflight = preflight or type(self).default_preflight()
        self.cache = (
            type(self).default_cache() if checker is None and cache is None else cache
        )
        self.checker = checker if checker is not None else type(self).default_checker()

    def verify(
        self,
        fn_or_binding: Callable | SpecBinding,
        *,
        timeout: float | None = None,
        force: bool = False,
    ) -> CheckResult:
        """For stacked declarations, verify the first binding (innermost decorator)."""
        binding = fn_or_binding
        if not isinstance(binding, SpecBinding):
            bindings = getattr(binding, "__microscopium__", ())
            if not bindings:
                return CheckResult(Verdict.ERROR, reason="No spec binding")
            binding = bindings[0]
        if binding.timeout is not None:
            timeout = (
                binding.timeout if timeout is None else min(timeout, binding.timeout)
            )
        if binding.lean:
            return type(self).default_proof_checker().check(binding, timeout)
        spec, config = binding.spec, binding.config
        filename = getattr(
            getattr(binding.function, "__code__", None), "co_filename", ""
        )
        if not filename or filename.startswith("<") or spec is None or config is None:
            return CheckResult(Verdict.ERROR, reason="Function source path unavailable")
        error = self.preflight.validate(spec, config, binding.operator)
        if error:
            return CheckResult(Verdict.ERROR, reason=error)
        cache = None if force else self.cache
        check = self.checker.check
        key = None
        if cache is not None:
            try:
                prepare = getattr(type(self.checker), "prepare_for_cache", None)
                if prepare is None:
                    key = cache.key(spec, config, binding.options)
                else:
                    prepared = prepare(self.checker)
                    if isinstance(prepared, CheckResult):
                        return prepared
                    identity, check = prepared
                    key = cache.key(spec, config, binding.options, identity=identity)
                cached = cache.read(key)
                if cached is not None:
                    return cached
            except (OSError, RuntimeError, ValueError):
                pass
        try:
            result = check(spec, config, binding.options, timeout)
        except Exception as error:
            return CheckResult(Verdict.ERROR, reason=f"{type(error).__name__}: {error}")
        if (
            cache is not None
            and key is not None
            and result.verdict not in (Verdict.TIMEOUT, Verdict.UNAVAILABLE)
        ):
            try:
                cache.write(key, result)
            except (OSError, RuntimeError, ValueError):
                pass
        return result
