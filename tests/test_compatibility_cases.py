"""The 24 cases that Clientele's cicerone_compat.py worked around (specs/SPEC-rewrite.md).

The number in each test name is the row in the spec.
"""

from __future__ import annotations

import pathlib  # noqa: TC003
import typing

import pytest

import cicerone


# Any, because a type checker asks for a check at each optional step, and these tests know the document
def parse(openapi: str = "3.1.0", **parts: typing.Any) -> typing.Any:
    return cicerone.parse_dict({"openapi": openapi, "info": {"title": "t", "version": "1"}, **parts})


def schema(value: typing.Any, openapi: str = "3.1.0", **others: typing.Any) -> tuple[typing.Any, typing.Any]:
    spec = parse(openapi, components={"schemas": {"A": value, **others}})
    return spec, spec.components.schemas["A"]


HEAD = "openapi: 3.0.0\ninfo: {title: t, version: 1.10}\n"


def test_01_unquoted_status_codes_are_strings() -> None:
    spec: typing.Any = cicerone.parse_text(HEAD + "paths: {/a: {get: {responses: {200: {description: ok}}}}}")
    assert spec.paths["/a"].get.responses["200"].description == "ok"


def test_02_unquoted_version_keeps_its_text() -> None:
    assert cicerone.parse_text(HEAD).info.version == "1.10"


def test_03_swagger_is_refused() -> None:
    with pytest.raises(cicerone.UnsupportedVersionError, match=r"Swagger 2\.0"):
        cicerone.parse_dict({"swagger": "2.0", "info": {"title": "t", "version": "1"}})


@pytest.mark.parametrize("name", ["spec.json", "spec.yaml", "spec"])
def test_04_json_and_yaml_whatever_the_name(tmp_path: pathlib.Path, name: str) -> None:
    for text in ('{"openapi": "3.0.0", "info": {"title": "t", "version": "1.10"}}', HEAD):
        (tmp_path / name).write_text(text)
        assert cicerone.parse_file(tmp_path / name).info.version == "1.10"


def test_05_nullable_type_list() -> None:
    spec, node = schema({"type": ["string", "null"]})
    assert node.types == ["string", "null"]
    assert spec.is_nullable(node)


def test_06_several_types() -> None:
    spec, node = schema({"type": ["string", "integer"], "minLength": 2})
    assert node.types == ["string", "integer"]
    assert node.min_length == 2
    assert not spec.is_nullable(node)


def test_07_only_null() -> None:
    assert schema({"type": ["null"]})[1].types == ["null"]


def test_08_content_media_type() -> None:
    node = schema({"type": "string", "contentMediaType": "image/png"})[1]
    assert (node.content_media_type, node.content_encoding, node.format) == ("image/png", None, None)


def test_09_type_lists_at_every_depth() -> None:
    inner = {"type": ["string", "null"]}
    node = schema({"prefixItems": [inner], "not": inner, "patternProperties": {"^a": inner}, "$defs": {"D": inner}})[1]
    for found in (node.prefix_items[0], node.not_, node.pattern_properties["^a"], node.defs["D"]):
        assert found.types == ["string", "null"]


def test_10_example_data_is_not_changed() -> None:
    example = {"schema": {"type": ["a", "b"]}, "$ref": "#/nowhere", "200": None}
    spec = parse(
        paths={"/a": {"get": {"responses": {"200": {"description": "", "content": {"x/y": {"example": example}}}}}}}
    )
    assert spec.paths["/a"].get.responses["200"].content["x/y"].example == example
    assert spec.problems == []


def test_11_keywords_are_typed() -> None:
    node = schema(
        {"enum": ["a"], "const": "a", "default": "a", "oneOf": [{}], "discriminator": {"propertyName": "kind"}}
    )[1]
    assert (node.enum, node.const, node.default) == (["a"], "a", "a")
    assert node.discriminator.property_name == "kind"
    operation = parse(paths={"/a": {"post": {"deprecated": True, "requestBody": {"required": True}}}}).paths["/a"].post
    assert operation.deprecated
    assert operation.request_body.required


@pytest.mark.parametrize("value", [0, False, None, ""])
def test_12_falsy_default_and_const(value: object) -> None:
    node = schema({"default": value, "const": value})[1]
    assert (node.has_default, node.default, node.has_const, node.const) == (True, value, True, value)
    empty = schema({})[1]
    assert (empty.has_default, empty.has_const) == (False, False)


def test_13_additional_properties_false() -> None:
    assert schema({"additionalProperties": False})[1].additional_properties is False
    assert schema({})[1].additional_properties is None


@pytest.mark.parametrize(("openapi", "nullable"), [("3.0.3", False), ("3.1.0", True), ("3.2.0", True)])
def test_14_keywords_next_to_a_ref(openapi: str, nullable: bool) -> None:
    spec, node = schema({"$ref": "#/components/schemas/B", "nullable": True, "title": "T"}, openapi, B={})
    assert node.title == "T"
    assert spec.is_nullable(node) is nullable


def test_15_boolean_schemas() -> None:
    node = schema({"properties": {"x": True, "y": False}, "items": False})[1]
    assert (node.properties, node.items) == ({"x": True, "y": False}, False)
    assert schema(True)[1] is True


def test_16_one_response_type() -> None:
    response = {"description": "ok"}
    spec = parse(paths={"/a": {"get": {"responses": {"200": response}}}}, components={"responses": {"R": response}})
    assert type(spec.paths["/a"].get.responses["200"]) is type(spec.components.responses["R"]) is cicerone.Response


def test_17_operation_parameter_replaces_the_one_on_the_path() -> None:
    def query(name: str, kind: str) -> dict[str, typing.Any]:
        return {"name": name, "in": "query", "schema": {"type": kind}}

    spec = parse(
        paths={
            "/a": {
                "parameters": [query("q", "string"), {"$ref": "#/components/parameters/P"}, query("z", "string")],
                "get": {"parameters": [query("q", "integer"), query("p", "integer")]},
                "put": {},
            }
        },
        components={"parameters": {"P": query("p", "string")}},
    )
    get, put = spec.operations()
    assert {p.name: p.schema_.type for p in get.parameters} == {"q": "integer", "p": "integer", "z": "string"}
    assert {p.name: p.schema_.type for p in put.parameters} == {"q": "string", "p": "string", "z": "string"}


def test_18_parameter_with_content() -> None:
    parameter = {"name": "f", "in": "query", "content": {"application/json": {"schema": {"type": "object"}}}}
    spec = parse(components={"parameters": {"F": parameter}})
    assert spec.components.parameters["F"].content["application/json"].schema_.type == "object"


@pytest.mark.parametrize(
    ("section", "target"),
    [("parameters", {"name": "q", "in": "query"}), ("responses", {"description": "ok"}), ("requestBodies", {})],
)
def test_19_20_chains(section: str, target: dict[str, typing.Any]) -> None:
    ref = f"#/components/{section}/"
    spec = parse(components={section: {"A": {"$ref": ref + "B"}, "B": {"$ref": ref + "C"}, "C": target}})
    found = {"parameters": "parameters", "responses": "responses", "requestBodies": "request_bodies"}[section]
    names = getattr(spec.components, found)
    assert spec.deref(names["A"]) is names["C"]


def test_21_escaped_component_names() -> None:
    spec = parse(
        components={"schemas": {"a/b~{c}": {"type": "string"}, "A": {"$ref": "#/components/schemas/a~1b~0%7Bc%7D"}}}
    )
    node = spec.components.schemas["A"]
    assert spec.component_name(node.ref) == ("schemas", "a/b~{c}")
    assert spec.deref(node).type == "string"


def test_22_ref_below_a_component_to_another_component() -> None:
    ref = {"$ref": "#/components/schemas/B/properties/k"}
    spec, node = schema(ref, B={"properties": {"k": {"$ref": "#/components/schemas/C"}}}, C={"type": "string"})
    assert spec.component_name(node.ref) == ("schemas", "C")
    spec, node = schema(ref, B={"properties": {"k": ref}})
    assert spec.component_name(node.ref) is None
    spec, node = schema(ref, B={})
    assert spec.component_name(node.ref) is None


def test_22_ref_below_a_component() -> None:
    spec, node = schema({"$ref": "#/components/schemas/B/properties/k"}, B={"properties": {"k": {"type": "string"}}})
    assert spec.component_name(node.ref) is None
    assert spec.deref(node) is spec.components.schemas["B"].properties["k"]


def test_23_ref_to_a_schema_under_paths() -> None:
    body = {"content": {"application/json": {"schema": {"type": "integer"}}}}
    spec = parse(
        paths={"/a": {"get": {"responses": {"200": body}}}},
        components={
            "schemas": {"A": {"$ref": "#/paths/~1a/get/responses/200/content/application~1json/schema"}},
        },
    )
    assert spec.deref(spec.components.schemas["A"]).type == "integer"


def test_24_path_item_ref() -> None:
    spec = parse(
        paths={"/a": {"$ref": "#/components/pathItems/X"}},
        components={"pathItems": {"X": {"get": {"operationId": "getA"}}}},
    )
    assert [(e.path, e.method, e.operation.operation_id) for e in spec.operations()] == [("/a", "GET", "getA")]


def test_stream_keywords_in_a_31_document() -> None:
    event = {"type": "object", "properties": {"data": {"contentMediaType": "application/json", "contentSchema": {}}}}
    media = {"itemSchema": event, "x-speakeasy-sse-sentinel": "[DONE]"}
    spec = parse(paths={"/s": {"get": {"responses": {"200": {"content": {"text/event-stream": media}}}}}})
    found = spec.paths["/s"].get.responses["200"].content["text/event-stream"]
    assert found.item_schema.properties["data"].content_schema.to_dict() == {}
    assert found.extensions == {"x-speakeasy-sse-sentinel": "[DONE]"}
