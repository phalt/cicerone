"""Documents from real APIs, and the example documents of the OpenAPI Initiative."""

from __future__ import annotations

import json
import pathlib

import pytest

import cicerone
from cicerone import yaml

FIXTURES = pathlib.Path(__file__).parent / "fixtures"
DOCUMENTS = sorted(
    path
    for path in FIXTURES.rglob("*")
    if (path.suffix in {".json", ".yaml"} and '"openapi"' in path.read_text()) or path.suffix == ".yaml"
)


@pytest.mark.parametrize("path", DOCUMENTS, ids=lambda path: path.name)
def test_nothing_is_lost_and_everything_is_typed(path: pathlib.Path) -> None:
    source = (json.loads if path.suffix == ".json" else yaml.load)(path.read_text(encoding="utf-8"))
    spec = cicerone.parse_file(path, strict=True)
    assert spec.to_dict() == source
    untyped = {
        f"{type(node).__name__}.{key}"
        for _, node in spec.walk()
        for key in node.model_extra or {}
        if not key.startswith("x-")
    }
    assert untyped == set()
