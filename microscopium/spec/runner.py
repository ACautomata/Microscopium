import os
from collections.abc import Callable, Iterable, Mapping
from dataclasses import replace
from pathlib import Path
from typing import Protocol, overload

from microscopium.spec.provenance import Evidence, Provenance
from microscopium.spec.binding import CheckOptions, SpecBinding
from microscopium.spec.result import BindingInfo, CheckResult, SuiteResult, Verdict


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
        evidence: dict[str, dict] | None = None,
        projects: Mapping[str, str | Path] | None = None,
    ):
        self.evidence = Evidence({} if evidence is None else evidence, supplied=evidence is not None)
        self.projects = dict(projects or {})
        self.preflight = preflight or type(self).default_preflight()
        self.cache = (
            type(self).default_cache() if checker is None and cache is None else cache
        )
        self.checker = checker if checker is not None else type(self).default_checker()

    def add_project(self, entry: str):
        name, _, root = entry.partition("=")
        if not name or not Path(root).is_absolute():
            raise ValueError("Expected Lean project NAME=/absolute/root")
        if name in self.projects:
            raise ValueError(f"Duplicate Lean project: {name}")
        self.projects[name] = Path(root)

    def resolve(self, binding: SpecBinding) -> SpecBinding:
        lean = binding.lean
        if not lean or lean.module is None:
            return binding
        if lean.project not in self.projects:
            raise ValueError(f"Unknown Lean project: {lean.project}")
        root = Path(self.projects[lean.project])
        if not root.is_absolute():
            raise ValueError(f"Lean project {lean.project} requires an absolute root")
        root = root.resolve(strict=True)
        relative = Path(*lean.module.split(".")).with_suffix(".lean")
        # Lake libraries may set srcDir. Never search generated dependencies.
        candidates = []
        for directory, children, files in os.walk(root):
            children[:] = [name for name in children if name not in {".git", ".lake"}]
            if relative.name in files:
                path = Path(directory) / relative.name
                if (
                    path.relative_to(root).parts[-len(relative.parts) :]
                    == relative.parts
                ):
                    candidates.append(path)
        if not candidates:
            raise ValueError(f"Missing Lean module {lean.module} in {lean.project}")
        if len(candidates) > 1:
            raise ValueError(
                f"Ambiguous Lean module {lean.module}: {sorted(candidates)}"
            )
        source = candidates[0].resolve(strict=True)
        if root not in source.parents:
            raise ValueError(f"Module {lean.module} outside project {lean.project}")
        return replace(binding, spec=source, resolved_root=root)

    def verify_all(
        self,
        bindings: Iterable[SpecBinding],
        *,
        timeout: float | None = None,
        force: bool = False,
    ) -> SuiteResult:
        bindings = tuple(bindings)
        relations = {}
        for binding in bindings:
            binding.register_relation(relations)
        entries = []
        for binding in bindings:
            resolved, result = self._run(binding, timeout, force)
            provenance = Provenance(resolved)
            info = replace(
                BindingInfo.capture(resolved),
                tests=self.evidence.select(resolved),
                implementation=Provenance.implementation(resolved),
                proof=Provenance.proof(resolved),
                git_sha=provenance.git_sha(),
                mathlib_version=provenance.mathlib_version(),
            )
            entries.append((info, result))
        return SuiteResult(entries)

    @overload
    def verify(
        self,
        fn_or_binding: SpecBinding,
        *,
        timeout: float | None = None,
        force: bool = False,
    ) -> CheckResult: ...

    @overload
    def verify(
        self,
        fn_or_binding: Callable,
        *,
        timeout: float | None = None,
        force: bool = False,
    ) -> SuiteResult: ...

    def verify(
        self,
        fn_or_binding: Callable | SpecBinding,
        *,
        timeout: float | None = None,
        force: bool = False,
    ) -> CheckResult | SuiteResult:
        """Check one binding or all declarations. Unbound functions raise ValueError."""
        if not isinstance(fn_or_binding, SpecBinding):
            bindings = getattr(fn_or_binding, "__microscopium__", ())
            if not bindings:
                name = getattr(fn_or_binding, "__qualname__", type(fn_or_binding).__name__)
                raise ValueError(f"{name} has no @check bindings")
            return self.verify_all(bindings, timeout=timeout, force=force)
        return self._run(fn_or_binding, timeout, force)[1]

    def _run(
        self, binding: SpecBinding, timeout: float | None, force: bool
    ) -> tuple[SpecBinding, CheckResult]:
        try:
            binding = self.resolve(binding)
            return binding, self._check(binding, timeout, force)
        except Exception as error:
            return binding, CheckResult(
                Verdict.ERROR, reason=f"{type(error).__name__}: {error}"
            )

    def _check(
        self, binding: SpecBinding, timeout: float | None, force: bool
    ) -> CheckResult:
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
        result = check(spec, config, binding.options, timeout)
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
