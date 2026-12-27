import re
from collections.abc import Callable
from pathlib import Path
from typing import Protocol

from tlacheck.spec.binding import CheckOptions, SpecBinding
from tlacheck.spec.result import CheckResult, Verdict


class Checker(Protocol):
    def check(
        self, spec: Path, config: Path, options: CheckOptions, timeout: float | None
    ) -> CheckResult: ...


class ResultCache(Protocol):
    def key(self, spec: Path, config: Path, options: CheckOptions) -> str: ...

    def read(self, key: str) -> CheckResult | None: ...

    def write(self, key: str, result: CheckResult) -> None: ...


class CheckRunner:
    default_checker: Callable[[], Checker]

    default_cache: Callable[[], ResultCache]

    def __init__(
        self, checker: Checker | None = None, *, cache: ResultCache | None = None
    ):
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
            bindings = getattr(binding, "__tlacheck__", ())
            if not bindings:
                return CheckResult(Verdict.ERROR, reason="No spec binding")
            binding = bindings[0]
        spec, config = binding.spec, binding.config
        filename = getattr(
            getattr(binding.function, "__code__", None), "co_filename", ""
        )
        if not filename or filename.startswith("<") or spec is None or config is None:
            return CheckResult(Verdict.ERROR, reason="Function source path unavailable")
        for path in (spec, config):
            if not path.is_file():
                return CheckResult(Verdict.ERROR, reason=f"Missing file {path}")
        try:
            source = spec.read_text(encoding="utf-8-sig")
        except (OSError, UnicodeError) as error:
            return CheckResult(Verdict.ERROR, reason=f"{spec}: {error}")
        definition = rf"^\s*{re.escape(binding.operator)}\s*(?:\([^)]*\)\s*)?=="
        if not re.search(definition, source, re.MULTILINE):
            return CheckResult(
                Verdict.ERROR, reason=f"Operator {binding.operator} missing from {spec}"
            )
        if binding.timeout is not None:
            timeout = (
                binding.timeout if timeout is None else min(timeout, binding.timeout)
            )
        cache = None if force else self.cache
        key = None
        if cache is not None:
            try:
                key = cache.key(spec, config, binding.options)
                cached = cache.read(key)
                if cached is not None:
                    return cached
            except (OSError, RuntimeError, ValueError):
                pass
        try:
            result = self.checker.check(spec, config, binding.options, timeout)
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
