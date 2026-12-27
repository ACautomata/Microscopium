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


class CheckDecorator:
    def __call__(
        self,
        function=None,
        *,
        spec: str | Path | None = None,
        config: str | Path | None = None,
        operator: str | None = None,
        timeout: float | None = 300,
        options: CheckOptions | None = None,
    ):
        def bind(fn):
            filename = fn.__code__.co_filename
            known = filename and not filename.startswith("<")
            base = Path(filename).parent
            model = base / (spec if spec is not None else f"specs/{fn.__name__}.tla")
            cfg = base / config if config is not None else model.with_suffix(".cfg")
            if not known:
                model = model if model.is_absolute() else None
                cfg = cfg if cfg.is_absolute() else None
            binding = SpecBinding(
                fn,
                model,
                cfg,
                fn.__name__ if operator is None else operator,
                timeout,
                options or CheckOptions(),
            )
            vars(fn).setdefault("__tlacheck__", []).append(binding)
            return fn

        return bind if function is None else bind(function)


check = CheckDecorator()
