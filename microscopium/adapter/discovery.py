import sys
from contextlib import contextmanager
from fnmatch import fnmatch
from importlib import import_module
from pathlib import Path
from types import ModuleType


class ModuleDiscovery:
    @contextmanager
    def _search_path(self, directory):
        original = sys.path.copy()
        sys.path.insert(0, str(directory))
        try:
            yield
        finally:
            sys.path[:] = original

    def discover(self, target, exclude):
        with self._search_path(Path.cwd()):
            if isinstance(target, (str, Path)):
                path = Path(target)
                if isinstance(target, Path) or path.exists():
                    return list(self._scan(path.resolve(), exclude))
                target = import_module(target)
            if isinstance(target, ModuleType) and hasattr(target, "__path__"):
                return [
                    module
                    for root in target.__path__
                    for module in self._scan(Path(root).resolve(), exclude)
                ]
            return [target]

    def _scan(self, root: Path, exclude):
        base = root if root.is_dir() else root.parent
        while (base / "__init__.py").is_file() and base != base.parent:
            base = base.parent
        with self._search_path(base):
            files = [root] if root.is_file() else sorted(root.rglob("*.py"))
            for file in files:
                relative = file.relative_to(root) if root.is_dir() else Path(file.name)
                if any(
                    fnmatch(name, pattern)
                    for pattern in exclude
                    for name in (relative.as_posix(), *relative.parts)
                ):
                    continue
                parts = file.relative_to(base).with_suffix("").parts
                if parts[-1] == "__init__":
                    parts = parts[:-1]
                module = import_module(".".join(parts))
                if Path(module.__file__).resolve() != file:
                    raise ImportError(
                        f"Module {module.__name__} already loaded from another path"
                    )
                yield module
