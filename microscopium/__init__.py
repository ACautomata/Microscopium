from microscopium.spec.manifest import Manifest
from microscopium.spec.provenance import Evidence
from microscopium.spec.relation import Condition, Relation
from microscopium.adapter.lean import LeanChecker
from microscopium.adapter.cache import FileCache
from microscopium.adapter.discovery import ModuleDiscovery
from microscopium.adapter.preflight import TlaPreflight
from microscopium.adapter.tlc import TlcChecker
from microscopium.spec import (
    Lean,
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
    "Manifest",
    "Evidence",
    "Condition",
    "Relation",
    "BindingInfo",
    "SuiteResult",
    "Checker",
    "CheckOptions",
    "CheckResult",
    "CounterexampleTrace",
    "CheckRunner",
    "Lean",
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
CheckRunner.default_proof_checker = LeanChecker
