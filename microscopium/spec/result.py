import json
from dataclasses import asdict, dataclass, field
from enum import StrEnum

from microscopium.spec.provenance import Provenance
from microscopium.spec.binding import CheckOptions, SpecBinding


class Verdict(StrEnum):
    PASSED = "PASSED"
    VIOLATED = "VIOLATED"
    UNPROVEN = "UNPROVEN"
    ERROR = "ERROR"
    TIMEOUT = "TIMEOUT"
    UNAVAILABLE = "UNAVAILABLE"


@dataclass(frozen=True)
class CounterexampleTrace:
    """Ordered states with values preserved as TLC expressions."""

    states: list[dict[str, str]]


@dataclass(frozen=True)
class CheckResult:
    verdict: Verdict
    reason: str | None = None
    raw_output: str = ""
    trace: CounterexampleTrace | None = None
    lean_version: str | None = None
    axioms: list[str] = field(default_factory=list)
    untrusted_axioms: list[str] = field(default_factory=list)

    def to_json(self) -> str:
        return json.dumps(asdict(self))

    @classmethod
    def from_json(cls, text: str) -> "CheckResult":
        return cls.from_dict(json.loads(text))

    @classmethod
    def from_dict(cls, data: dict) -> "CheckResult":
        trace = data.get("trace")
        return cls(
            **{
                **data,
                "verdict": Verdict(data["verdict"]),
                "trace": CounterexampleTrace(**trace) if trace is not None else None,
            }
        )


@dataclass(frozen=True)
class BindingInfo:
    """Serializable binding identity without importing code on deserialization."""

    module: str
    function: str
    spec: str | None
    config: str | None
    operator: str
    timeout: float | None
    options: CheckOptions
    language: str = "tla"
    theorem: str | None = None
    trusted_axioms: tuple[str, ...] = ()
    project_root: str | None = None
    project: str | None = None
    lean_module: str | None = None

    relation: dict | None = None
    implementation: dict = field(default_factory=dict)
    proof: dict = field(default_factory=dict)
    tests: dict = field(default_factory=dict)
    git_sha: str | None = None
    mathlib_version: str | None = None

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def capture(cls, binding: SpecBinding) -> "BindingInfo":
        lean = binding.lean
        return cls(
            binding.function.__module__,
            binding.function.__qualname__,
            str(binding.spec) if binding.spec and not (lean and lean.module) else None,
            str(binding.config) if binding.config else None,
            binding.operator,
            binding.timeout,
            binding.options,
            binding.language,
            lean.theorem if lean else None,
            tuple(lean.trusted_axioms) if lean else (),
            str(lean.project_root) if lean and lean.project_root is not None else None,
            lean.project if lean else None,
            lean.module if lean else None,
            binding.relation.to_dict() if binding.relation else None,
        )


@dataclass(frozen=True)
class SuiteResult:
    entries: list[tuple[BindingInfo, CheckResult]]
    microscopium_version: str | None = field(default_factory=Provenance.version)

    @property
    def tests_passed(self) -> bool:
        return all(
            record["status"] == "passed"
            for info, _ in self.entries
            for record in info.tests.values()
        )

    def to_json(self) -> str:
        return json.dumps(
            {
                "schema_version": 1,
                "microscopium_version": self.microscopium_version,
                "entries": [
                    {"binding": info.to_dict(), "result": asdict(result)}
                    for info, result in self.entries
                ],
            }
        )

    @classmethod
    def from_json(cls, text: str) -> "SuiteResult":
        entries = []
        report = json.loads(text)
        if not isinstance(report, dict) or not isinstance(report.get("entries"), list):
            raise ValueError("Expected a report with an entries array")
        version = report.get("schema_version", 1)
        if type(version) is not int or version != 1:
            raise ValueError("Unsupported report schema")
        try:
            for item in report["entries"]:
                binding = item["binding"]
                binding["options"] = CheckOptions(**binding["options"])
                binding["trusted_axioms"] = tuple(binding.get("trusted_axioms", ()))
                entries.append(
                    (BindingInfo(**binding), CheckResult.from_dict(item["result"]))
                )
        except (KeyError, TypeError, AttributeError) as error:
            raise ValueError("Invalid report entry") from error
        return cls(entries, report.get("microscopium_version"))
