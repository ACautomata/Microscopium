from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path


@dataclass(frozen=True)
class CheckOptions:
    workers: int = 1
    check_deadlock: bool = True
    depth: int | None = None
    extra_args: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class SpecBinding:
    function: Callable
    spec: Path | None
    config: Path | None
    operator: str
    timeout: float | None
    options: CheckOptions


@dataclass(frozen=True)
class TLA:
    path: str | Path | None = None
    config: str | Path | None = None
    operator: str | None = None
    options: CheckOptions = field(default_factory=CheckOptions)


class CheckDecorator:
    def __call__(self, spec: TLA, *, timeout: float | None = 300):
        def bind(fn):
            filename = fn.__code__.co_filename
            known = filename and not filename.startswith("<")
            base = Path(filename).parent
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
            )
            vars(fn).setdefault("__microscopium__", []).append(binding)
            return fn

        return bind


check = CheckDecorator()
