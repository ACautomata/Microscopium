import json
from dataclasses import dataclass, replace

from microscopium.spec.provenance import Evidence, Provenance
from microscopium.spec.runner import CheckRunner


@dataclass
class Manifest:
    """Logical Lean module relations and independent coverage requirements."""

    relations: list[dict]
    coverage: dict

    @classmethod
    def build(
        cls,
        bindings,
        *,
        strict=False,
        required=(),
        required_functions=(),
        projects=None,
        evidence=None,
    ):
        required = set(required)
        required_functions = set(required_functions)
        runner = CheckRunner(projects=projects)
        records = Evidence({} if evidence is None else evidence).records
        by_id = {}
        for binding in bindings:
            relation, lean = binding.relation, binding.lean
            if not relation or not lean or not lean.module:
                continue
            if relation.id in by_id:
                raise ValueError(f"Duplicate relation id {relation.id!r}")
            fn = binding.function
            try:
                resolved = runner.resolve(binding)
            except (OSError, ValueError, RuntimeError):
                resolved = replace(binding, spec=None)
            by_id[relation.id] = relation.to_dict() | {
                "function": f"{fn.__module__}.{fn.__qualname__}",
                "project": lean.project,
                "module": lean.module,
                "theorem": lean.theorem,
                "implementation": Provenance.implementation(binding),
                "proof": Provenance.proof(resolved),
            }
        rows = [by_id[key] for key in sorted(by_id)]
        gaps = []
        if strict:
            for row in rows:
                if not row["proof"]["raw"]:
                    gaps.append({"reason": "unresolved_module", "id": row["id"]})
                if not row["implementation"]["ast"]:
                    gaps.append({"reason": "unresolved_function", "id": row["id"]})
                for test in row["tests"]:
                    status = records.get(test, {}).get("status", "missing")
                    if status != "passed":
                        gaps.append(
                            {"reason": "test_" + status, "id": row["id"], "test": test}
                        )
        if strict and not rows:
            gaps.append({"reason": "empty"})
        for key in sorted(required - by_id.keys()):
            gaps.append({"reason": "missing_relation", "id": key})
        for name in sorted(required_functions - {row["function"] for row in rows}):
            gaps.append({"reason": "missing_function", "function": name})
        return cls(
            rows,
            {
                "strict": strict,
                "required": sorted(required),
                "required_functions": sorted(required_functions),
                "passed": not gaps,
                "gaps": gaps,
            },
        )

    @property
    def passed(self) -> bool:
        return self.coverage["passed"]

    def to_dict(self) -> dict:
        return {
            "schema_version": 1,
            "relations": self.relations,
            "coverage": self.coverage,
        }

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), sort_keys=True)
