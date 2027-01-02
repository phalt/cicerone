from __future__ import annotations

import typing

import pydantic
import pytest

import cicerone


def parse(**parts: typing.Any) -> typing.Any:
    return cicerone.parse_dict({"openapi": "3.1.0", "info": {"title": "t", "version": "1"}, **parts})


def test_what_is_absent_has_the_default_of_openapi() -> None:
    spec = parse(paths={"/a": {"get": {}}}, components={"schemas": {"A": {}}})
    operation, schema = spec.paths["/a"].get, spec.components.schemas["A"]
    assert (operation.parameters, operation.deprecated, operation.request_body) == ([], False, None)
    assert (schema.properties, schema.required, schema.nullable, schema.items) == ({}, [], False, None)
    assert (schema.to_dict(), operation.to_dict()) == ({}, {})


def test_null_and_empty_are_not_absent() -> None:
    source = {"properties": {}, "enum": [], "default": None}
    assert parse(components={"schemas": {"A": source}}).components.schemas["A"].to_dict() == source


def test_objects_do_not_change() -> None:
    spec = parse()
    with pytest.raises(pydantic.ValidationError, match="frozen"):
        spec.info.title = "other"


def test_paths_are_a_dictionary_without_the_extensions() -> None:
    paths = parse(paths={"/a": {}, "x-meta": {"a": 1}, "/b": {}}).paths
    assert (list(paths), len(paths), "/a" in paths, "x-meta" in paths) == (["/a", "/b"], 2, True, False)
    assert (paths.get("/c"), list(paths.keys()), len(paths.values())) == (None, ["/a", "/b"], 2)
    assert paths.extensions == {"x-meta": {"a": 1}}


def test_callback_can_be_a_reference() -> None:
    spec = parse(
        paths={"/a": {"post": {"callbacks": {"done": {"$ref": "#/components/callbacks/Done"}}}}},
        components={"callbacks": {"Done": {"{$request.body#/url}": {"post": {"operationId": "done"}}}}},
    )
    callback = spec.deref(spec.paths["/a"].post.callbacks["done"])
    assert callback["{$request.body#/url}"].post.operation_id == "done"


def test_operations_of_openapi_32() -> None:
    spec = parse(paths={"/a": {"query": {}, "additionalOperations": {"COPY": {"summary": "c"}}, "get": {}}})
    assert [(each.method, each.operation.summary) for each in spec.operations()] == [
        ("GET", None),
        ("QUERY", None),
        ("COPY", "c"),
    ]


def test_security_and_servers_that_apply() -> None:
    top, item, own = ([{"url": f"https://{name}"}] for name in ("top", "item", "own"))
    spec = parse(
        servers=top,
        security=[{"key": []}],
        paths={
            "/a": {"get": {}, "put": {"security": [], "servers": own}, "servers": item},
            "/b": {"get": {"security": [{"other": ["read"]}]}},
        },
    )
    assert [(each.security, each.servers[0].url) for each in spec.operations()] == [
        ([{"key": []}], "https://item"),
        ([], "https://own"),
        ([{"other": ["read"]}], "https://top"),
    ]


def test_parameters_with_no_target_stay_separate() -> None:
    refs = [{"$ref": "#/components/parameters/A"}, {"$ref": "#/components/parameters/B"}]
    (endpoint,) = parse(paths={"/a": {"get": {"parameters": refs}}}).operations()
    assert [parameter.ref for parameter in endpoint.parameters] == [ref["$ref"] for ref in refs]


def test_a_path_item_with_a_ref_and_fields() -> None:
    spec = parse(
        paths={"/a": {"$ref": "#/components/pathItems/X", "get": {"summary": "own"}}},
        components={"pathItems": {"X": {"get": {"summary": "shared"}, "put": {}}}},
    )
    assert [(each.method, each.operation.summary) for each in spec.operations()] == [("GET", "own"), ("PUT", None)]


@pytest.mark.parametrize(
    ("schema", "expected"),
    [
        (True, True),
        (False, False),
        ({}, False),
        ({"nullable": True}, True),
        ({"type": "null"}, True),
        ({"anyOf": [{"type": "string"}, {"type": "null"}]}, True),
        ({"oneOf": [True, {"type": ["integer", "null"]}]}, True),
        ({"allOf": [{"type": "null"}]}, False),
    ],
)
def test_nullable(schema: typing.Any, expected: bool) -> None:
    spec = parse(components={"schemas": {"A": schema}})
    assert spec.is_nullable(spec.components.schemas["A"]) is expected


@pytest.mark.parametrize(
    ("ref", "message"),
    [
        ("#/components/schemas/Gone", "does not exist"),
        ("#/components/schemas/A/title", "does not exist"),
        ("#/components/responses/R", "is a Response, not a Schema"),
        ("#/components/schemas/A/x-n", "is not a Schema"),
        ("#/tags/7", "does not exist"),
        ("#/info/title/x", "does not exist"),
        ("#/tags/one", "does not exist"),
        ("#/components/schemas/Loop", "is a loop"),
        ("#name", "points to an anchor"),
        ("other.yaml#/A", "points to another document"),
        ("https://example.com/a.json", "points to another document"),
    ],
)
def test_references_that_cannot_be_followed(ref: str, message: str) -> None:
    spec = parse(
        tags=[{"name": "a"}],
        components={
            "schemas": {"A": {"x-n": 5}, "Bad": {"$ref": ref}, "Loop": {"$ref": "#/components/schemas/Loop"}},
            "responses": {"R": {}},
        },
    )
    with pytest.raises(cicerone.RefError, match=message):
        spec.deref(spec.components.schemas["Bad"])
    assert "#/components/schemas/Bad" in [problem.pointer for problem in spec.problems]


def test_reference_below_an_old_json_schema_keyword() -> None:
    schema = {"$ref": "#/components/schemas/A/definitions/B", "definitions": {"B": {"type": "string"}}}
    spec = parse(components={"schemas": {"A": schema}})
    assert spec.deref(spec.components.schemas["A"]).type == "string"


def test_tuples_with_prefix_items() -> None:
    name, count = {"type": "string"}, {"type": "integer"}
    pair = {"type": "array", "prefixItems": [name, {"$ref": "#/components/schemas/Count"}, True], "items": False}
    spec = parse(components={"schemas": {"Pair": pair, "Count": count}})
    node = spec.components.schemas["Pair"]
    assert [spec.deref(item).type for item in node.prefix_items[:2]] == ["string", "integer"]
    assert node.prefix_items[2] is True
    assert spec.components.schemas["Count"].prefix_items == []
    assert node.items is False
    assert ("#/components/schemas/Pair/prefixItems/1", node.prefix_items[1]) in list(spec.walk())
    assert spec.to_dict()["components"]["schemas"]["Pair"] == pair
    assert spec.problems == []


def test_every_pointer_from_walk_resolves() -> None:
    spec = parse(
        paths={"/a~b/{100%}": {"get": {"responses": {"200": {}}, "x-a": 1}}},
        components={"schemas": {"A": {"allOf": [{"title": "x"}, True]}}},
    )
    found = {pointer: node for pointer, node in spec.walk() if pointer != "#"}
    assert "#/paths/~1a~0b~1{100%25}/get/responses/200" in found
    assert "#/components/schemas/A/allOf/0" in found
    for pointer, node in found.items():
        assert spec.resolve(pointer, type(node)) is node


def test_repr_is_short() -> None:
    schemas = {name: {"type": "string"} for name in "ABCDE"}
    spec = parse(components={"schemas": schemas})
    assert repr(spec.components) == "Components(schemas=<5 items>)"
    assert str(spec.components.schemas["A"]) == "Schema(type='string')"
    assert repr(spec) == "OpenAPI(openapi='3.1.0', info=Info(...), components=Components(...))"


def test_only_pydantic_is_required() -> None:
    import importlib.metadata

    assert importlib.metadata.requires("cicerone") == ["pydantic>=2.12", "pyyaml>=6.0.1; extra == 'yaml'"]
    assert cicerone.__version__ == importlib.metadata.version("cicerone")
