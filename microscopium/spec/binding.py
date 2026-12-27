import re
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from microscopium.spec.relation import Relation


@dataclass(frozen=True)
class CheckOptions:
    workers: int = 1
    check_deadlock: bool = True
    depth: int | None = None
    extra_args: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class Lean:
    path: str | Path | None = None
    theorem: str | None = None
    trusted_axioms: tuple[str, ...] = ()
    project_root: str | Path | None = None
    project: str | None = None
    module: str | None = None

    def __post_init__(self):
        if self.project is None and self.module is None and self.path is not None:
            return
        if self.path is not None or self.project_root is not None:
            raise ValueError("Module bindings cannot specify path or project_root")
        if not isinstance(self.project, str) or not re.fullmatch(
            r"[\w][\w-]*", self.project
        ):
            raise ValueError(f"Invalid Lean project: {self.project!r}")
        for field, value in (("module", self.module), ("theorem", self.theorem)):
            if (
                not isinstance(value, str)
                or not all(
                    part.replace("'", "_").isidentifier() for part in value.split(".")
                )
                or value.endswith(".lean")
            ):
                raise ValueError(f"Invalid Lean {field}: {value!r}")


@dataclass(frozen=True)
class SpecBinding:
    function: Callable
    spec: Path | None
    config: Path | None
    operator: str
    timeout: float | None
    options: CheckOptions
    lean: Lean | None = None
    resolved_root: Path | None = None
    relation: Relation | None = None

    def lake_root(self) -> Path | None:
        if not self.lean or not self.spec:
            return None
        source = self.spec.resolve()
        if self.resolved_root or (
            self.lean and self.lean.project_root is not None
        ):
            base = Path(self.function.__code__.co_filename).parent
            root = self.resolved_root or (base / self.lean.project_root).resolve()
            if root not in source.parents or not self.is_project(root):
                raise ValueError(f"Invalid Lake project_root: {root}")
        else:
            root = next(
                (path for path in source.parents if self.is_project(path)), None
            )
        return root

    def is_project(self, path: Path) -> bool:
        return any(
            (path / name).is_file() for name in ("lakefile.lean", "lakefile.toml")
        )

    def register_relation(self, relations):
        if self.relation is None:
            return
        key = self.relation.id
        if key in relations:
            first, second = relations[key].function, self.function
            raise ValueError(
                f"Duplicate relation id {key!r} on "
                f"{first.__module__}.{first.__qualname__} and "
                f"{second.__module__}.{second.__qualname__}"
            )
        relations[key] = self

    @property
    def language(self) -> str:
        return "lean" if self.lean else "tla"


@dataclass(frozen=True)
class TLA:
    path: str | Path | None = None
    config: str | Path | None = None
    operator: str | None = None
    options: CheckOptions = field(default_factory=CheckOptions)


_DEFAULT_TIMEOUT = object()


class CheckDecorator:
    def __call__(
        self,
        spec: TLA | Lean,
        *,
        timeout=_DEFAULT_TIMEOUT,
        relation: Relation | None = None,
    ):
        if relation is not None and not isinstance(relation, Relation):
            raise ValueError("Expected a Relation for relation")
        if timeout is _DEFAULT_TIMEOUT:
            timeout = None if isinstance(spec, Lean) else 300

        def bind(fn):
            filename = fn.__code__.co_filename
            known = filename and not filename.startswith("<")
            base = Path(filename).parent
            if isinstance(spec, Lean):
                path = base / spec.path if spec.path is not None else None
                binding = SpecBinding(
                    fn,
                    path if known or (path and path.is_absolute()) else None,
                    None,
                    "",
                    timeout,
                    CheckOptions(),
                    spec,
                    relation=relation,
                )
            else:
                model = base / (
                    spec.path if spec.path is not None else f"specs/{fn.__name__}.tla"
                )
                cfg = (
                    base / spec.config
                    if spec.config is not None
                    else model.with_suffix(".cfg")
                )
                if not known:
                    model = model if model.is_absolute() else None
                    cfg = cfg if cfg.is_absolute() else None
                binding = SpecBinding(
                    fn,
                    model,
                    cfg,
                    fn.__name__ if spec.operator is None else spec.operator,
                    timeout,
                    spec.options,
                    relation=relation,
                )
            vars(fn).setdefault("__microscopium__", []).append(binding)
            return fn

        return bind


check = CheckDecorator()
