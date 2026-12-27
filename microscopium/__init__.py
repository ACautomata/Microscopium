from microscopium.adapter.cache import FileCache
from microscopium.adapter.discovery import ModuleDiscovery
from microscopium.adapter.preflight import TlaPreflight
from microscopium.adapter.tlc import TlcChecker
from microscopium.spec import (
    TLA,
    BindingInfo,
    Checker,
    CheckOptions,
    CheckResult,
    CheckRunner,
    CounterexampleTrace,
    SpecBinding,
    SpecRegistry,
    SuiteResult,
    Verdict,
    check,
)

__all__ = [
    "BindingInfo",
    "SuiteResult",
    "Checker",
    "CheckOptions",
    "CheckResult",
    "CounterexampleTrace",
    "CheckRunner",
    "TLA",
    "SpecBinding",
    "SpecRegistry",
    "Verdict",
    "check",
]


CheckRunner.default_checker = TlcChecker
CheckRunner.default_cache = FileCache

CheckRunner.default_preflight = TlaPreflight
SpecRegistry.discovery = ModuleDiscovery()
