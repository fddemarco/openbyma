# Local type stubs

When a dependency ships no (or wrong) type information, add a `.pyi` stub here,
mirroring the package path (e.g. `typings/somelib/__init__.pyi`), instead of
silencing the checker with ignore comments. pyrefly reads this directory
(`search-path` under `[tool.pyrefly]` in pyproject.toml).
Prefer an existing `types-*` package from PyPI when there is one.
