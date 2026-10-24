# Local type stubs

When a dependency ships no (or wrong) type information, add a `.pyi` stub here,
mirroring the package path (e.g. `typings/somelib/__init__.pyi`), instead of
silencing the checkers with ignore comments. Both ty and pyrefly read this
directory (see `[tool.ty.environment]` and `[tool.pyrefly]` in pyproject.toml).
Prefer an existing `types-*` package from PyPI when there is one.
