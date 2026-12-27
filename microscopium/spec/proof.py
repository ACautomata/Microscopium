from dataclasses import dataclass

from microscopium.spec.binding import Lean
from microscopium.spec.result import CheckResult, Verdict


@dataclass(frozen=True)
class ProofPolicy:
    target: Lean

    def validate(self) -> CheckResult | None:
        if "sorryAx" in self.target.trusted_axioms:
            return CheckResult(Verdict.ERROR, "sorryAx cannot be trusted")
        return None

    def assess(
        self,
        *,
        theorem_count: int,
        dependencies: list[str],
        has_placeholder: bool,
        unsolved: bool,
        diagnostics: str,
        version: str,
    ) -> CheckResult:
        if theorem_count < 1:
            reason = "No local theorem"
            if self.target.theorem is not None:
                reason += f" named {self.target.theorem!r}"
            return CheckResult(Verdict.ERROR, reason, diagnostics, lean_version=version)
        if unsolved:
            return CheckResult(
                Verdict.UNPROVEN, diagnostics, diagnostics, lean_version=version
            )
        axioms = set(dependencies)
        # Anonymous examples leave a diagnostic but no environment entry.
        if self.target.theorem is None and has_placeholder:
            axioms.add("sorryAx")
        trusted = {"propext", "Classical.choice", "Quot.sound"}
        unknown = sorted(axioms - trusted - set(self.target.trusted_axioms))
        return CheckResult(
            Verdict.UNPROVEN if unknown else Verdict.PASSED,
            reason=f"Untrusted axioms: {', '.join(unknown)}" if unknown else None,
            raw_output=diagnostics,
            lean_version=version,
            axioms=sorted(axioms),
            untrusted_axioms=unknown,
        )
