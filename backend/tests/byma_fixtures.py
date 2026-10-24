"""Helpers for the BYMA fixtures (copied from carvalab/openbymadata, MIT; see
tests/fixtures/byma/LICENSE-openbymadata)."""

import json
from pathlib import Path
from typing import Any

FIXTURES = Path(__file__).parent / "fixtures" / "byma"


def load(name: str) -> Any:
    return json.loads((FIXTURES / f"{name}.json").read_text())


def fixture_name(path: str) -> str:
    """Fixture file name for an endpoint path (``/`` replaced by ``_``)."""
    return path.replace("/", "_")
