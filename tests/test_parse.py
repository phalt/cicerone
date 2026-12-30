from __future__ import annotations

import copy
import http.server
import json
import sys
import threading
import typing

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

import cicerone

if typing.TYPE_CHECKING:
    import pathlib

INFO = {"title": "t", "version": "1"}


def document(**parts: typing.Any) -> dict[str, typing.Any]:
    return {"openapi": "3.1.0", "info": INFO, **parts}


# What is wrong, and where the problem must point
MISTAKES: list[tuple[dict[str, typing.Any], str]] = [
    ({"components": {"schemas": {"A": {"required": True, "title": "A"}}}}, "#/components/schemas/A/required"),
    (
        {"components": {"schemas": {"A": {"properties": {"a/b": {"type": 5}}}}}},
        "#/components/schemas/A/properties/a~1b/type",
    ),
    ({"components": {"schemas": {"A": {"minLength": "3"}}}}, "#/components/schemas/A/minLength"),
    ({"components": {"schemas": {"A": {"discriminator": {"mapping": {}}}}}}, "#/components/schemas/A/discriminator"),
    ({"components": {"schemas": {"schema": {"oneOf": [{}, 7, {}]}}}}, "#/components/schemas/schema/oneOf/1"),
    ({"components": {"parameters": {"P": {"in": "query"}}}}, "#/components/parameters/P"),
    ({"paths": {"/a": {"get": "oops"}}}, "#/paths/~1a/get"),
    ({"paths": {"/a": {"get": {"responses": {"200": None}}}}}, "#/paths/~1a/get/responses/200"),
    ({"paths": {"entries": 4}}, "#/paths/entries"),
    ({"paths": []}, "#/paths"),
    ({"tags": [{"name": "a"}, {}, {"name": "b"}]}, "#/tags/1"),
    ({"servers": [{"url": 1}]}, "#/servers/0/url"),
]


@pytest.mark.parametrize(("parts", "pointer"), MISTAKES)
def test_a_mistake_is_a_problem_and_nothing_is_lost(parts: dict[str, typing.Any], pointer: str) -> None:
    source = document(**parts)
    before = copy.deepcopy(source)
    spec = cicerone.parse_dict(source)
    assert spec.problems[0].pointer == pointer
    assert spec.to_dict() == source == before


def test_a_mistake_does_not_remove_what_is_next_to_it() -> None:
    spec = cicerone.parse_dict(document(tags=[{"name": "a"}, {}, 5, {"name": "b"}]))
    assert [tag.name for tag in spec.tags] == ["a", "b"]
    assert [(problem.pointer, problem.value) for problem in spec.problems] == [("#/tags/2", 5), ("#/tags/1", {})]


def test_a_correct_document_has_no_problems() -> None:
    assert cicerone.parse_dict(document(), strict=True).problems == []


def test_strict_reports_all_problems() -> None:
    source = document(tags=[{}], servers=5, components={"schemas": {"A": {"$ref": "#/components/schemas/Gone"}}})
    with pytest.raises(cicerone.ParseError) as caught:
        cicerone.parse_dict(source, strict=True)
    assert {problem.pointer for problem in caught.value.problems} == {
        "#/tags/0",
        "#/servers",
        "#/components/schemas/A",
    }
    assert "#/components/schemas/A: #/components/schemas/Gone does not exist" in str(caught.value)


@pytest.mark.parametrize(
    "info",
    [None, {}, {"title": "t"}, {"title": "t", "version": 1}, []],
    ids=["null", "empty", "no version", "number", "list"],
)
def test_a_broken_root_is_an_error(info: object) -> None:
    with pytest.raises(cicerone.ParseError):
        cicerone.parse_dict({"openapi": "3.0.0", "info": info})


@pytest.mark.parametrize("version", ["3.0.0", "3.0.4", "3.1.2", "3.2.1", "3.1", "3.1.0-rc1"])
def test_supported_versions(version: str) -> None:
    assert cicerone.parse_dict({"openapi": version, "info": INFO}).openapi == version


@pytest.mark.parametrize("version", ["2.0", "3.3.0", "3.10.0", "4.0.0", "", None, 3.1])
def test_other_versions_are_refused(version: object) -> None:
    with pytest.raises(cicerone.UnsupportedVersionError):
        cicerone.parse_dict({"openapi": version, "info": INFO})


def test_no_version_is_refused() -> None:
    with pytest.raises(cicerone.UnsupportedVersionError, match="no `openapi` field"):
        cicerone.parse_dict({"info": INFO})


@pytest.mark.parametrize("text", ["", "[]", "a: [", '{"openapi": '])
def test_text_that_is_not_a_document(text: str) -> None:
    with pytest.raises(cicerone.ParseError):
        cicerone.parse_text(text)


def test_a_file_with_a_byte_order_mark(tmp_path: pathlib.Path) -> None:
    path = tmp_path / "spec.json"
    path.write_text(json.dumps(document()), encoding="utf-8-sig")
    assert cicerone.parse_file(str(path)).info.title == "t"


@pytest.fixture
def server() -> typing.Iterator[str]:
    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            body = b"openapi: 3.0.0\ninfo: {title: caf\xc3\xa9, version: 1}\n"
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, format: str, *args: object) -> None:
            pass

    with http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler) as running:
        threading.Thread(target=running.serve_forever, daemon=True).start()
        yield f"http://127.0.0.1:{running.server_port}/openapi"
        running.shutdown()


def test_url(server: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("no_proxy", "127.0.0.1")
    assert cicerone.parse_url(server).info.title == "café"


def test_only_http_urls() -> None:
    with pytest.raises(ValueError, match="Not an http or https URL"):
        cicerone.parse_url("file:///etc/passwd")


def test_json_does_not_need_pyyaml(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(sys.modules, "yaml", None)
    monkeypatch.delitem(sys.modules, "cicerone.yaml", raising=False)
    monkeypatch.delattr(cicerone, "yaml", raising=False)
    assert cicerone.parse_text(json.dumps(document())).info.title == "t"
    with pytest.raises(ModuleNotFoundError, match=r"cicerone\[yaml\]"):
        cicerone.parse_text("openapi: 3.0.0")
    with pytest.raises(cicerone.ParseError, match="Not JSON"):
        cicerone.parse_text("{")


SCALARS = st.none() | st.booleans() | st.integers() | st.floats(allow_nan=False) | st.text(max_size=5)
NAMES = st.sampled_from(
    ["$ref", "type", "items", "properties", "allOf", "get", "/a", "200", "schema", "content", "name", "in", "x-a"]
)
JSON = st.recursive(
    SCALARS, lambda inner: st.lists(inner, max_size=3) | st.dictionaries(NAMES | st.text(max_size=3), inner, max_size=4)
)


@settings(max_examples=300, deadline=None)
@given(paths=JSON, schemas=JSON, more=st.dictionaries(st.text(max_size=4), JSON, max_size=2))
def test_any_json_below_the_root_parses_and_is_kept(paths: object, schemas: object, more: dict[str, object]) -> None:
    source = {**more, **document(paths=paths, components={"schemas": schemas})}
    spec = cicerone.parse_dict(source)
    assert spec.to_dict() == source
    list(spec.operations())
    assert isinstance(spec.problems, list)


def test_the_same_object_in_two_places() -> None:
    parameters = [5, {"name": "x", "in": "query"}, {"name": "y", "in": "query"}]
    schema = {"required": True}
    source = document(
        paths={"/a": {"parameters": parameters}, "/b": {"parameters": parameters}},
        components={"schemas": {"A": schema, "B": schema}},
    )
    before = copy.deepcopy(source)
    spec = cicerone.parse_dict(source)
    assert spec.to_dict() == source == before
    assert [parameter.name for parameter in spec.paths["/b"].parameters] == ["x", "y"]
    assert len(spec.problems) == 4


def test_pointers_are_about_the_source_when_a_list_has_a_wrong_item() -> None:
    all_of = [None, {"type": "string"}, 5, {"type": "integer"}, {"required": True, "title": "last"}]
    ref = "#/components/schemas/A/allOf"
    source = document(
        components={"schemas": {"A": {"allOf": all_of}, "B": {"$ref": f"{ref}/3"}, "C": {"$ref": f"{ref}/0"}}}
    )
    spec: typing.Any = cicerone.parse_dict(source)
    assert spec.to_dict() == source
    assert spec.deref(spec.components.schemas["B"]).type == "integer"
    assert [pointer for pointer, _ in spec.walk() if "allOf" in pointer] == [f"{ref}/1", f"{ref}/3", f"{ref}/4"]
    assert {problem.pointer for problem in spec.problems} == {
        f"{ref}/0",
        f"{ref}/2",
        f"{ref}/4/required",
        "#/components/schemas/C",
    }


def test_a_mistake_that_shows_only_in_the_second_round() -> None:
    parameters = [7, {"name": "ok", "in": "query"}, {"name": 5, "in": "query"}]
    source = document(paths={"/a": {"parameters": parameters}})
    spec = cicerone.parse_dict(source)
    assert spec.to_dict() == source
    assert [parameter.name for parameter in spec.paths["/a"].parameters] == ["ok"]
    assert {problem.pointer for problem in spec.problems} == {
        "#/paths/~1a/parameters/0",
        "#/paths/~1a/parameters/2/name",
        "#/paths/~1a/parameters/2",
    }


@pytest.mark.parametrize(
    "schema",
    [
        {"read_only": "zz"},
        {"ref": "zz", "not_": 1},
        {"readOnly": False, "read_only": "zz"},
        {"\0a": 1, "properties": {"\0b": 5}},
    ],
)
def test_keys_that_look_like_names_in_cicerone(schema: dict[str, typing.Any]) -> None:
    source = document(components={"schemas": {"A": schema}}, tags=[{"name": "a", "ref": 5}])
    spec = cicerone.parse_dict(source)
    assert spec.to_dict() == source
    assert not [problem for problem in spec.problems if problem.pointer.startswith("#/tags")]


@pytest.mark.parametrize(
    ("openapi", "path_item", "missing"),
    [
        ("3.0.3", {"get": {}}, ["#/paths/~1a/get"]),
        ("3.1.0", {"get": {}}, []),
        ("3.1.0", {"get": {"requestBody": {}, "responses": {"200": {}}}}, ["requestBody", "200"]),
        ("3.2.0", {"get": {"responses": {"200": {}}}}, []),
    ],
)
def test_required_fields(openapi: str, path_item: dict[str, typing.Any], missing: list[str]) -> None:
    spec = cicerone.parse_dict({"openapi": openapi, "info": INFO, "paths": {"/a": path_item}})
    assert [problem.pointer.endswith(end) for problem, end in zip(spec.problems, missing, strict=True)] == [
        True for _ in missing
    ]


@pytest.mark.parametrize("value", ["!!int abc", "!!float x", "!!bool abc", "!!map [1]", "!!set {a}", "9" * 5000])
def test_yaml_values_that_cannot_be_read(value: str) -> None:
    with pytest.raises(cicerone.ParseError):
        cicerone.parse_text(f"openapi: 3.1.0\ninfo: {{title: t, version: 1}}\nx-a: {value}\n")


def test_too_many_levels() -> None:
    schema: dict[str, typing.Any] = {"example": []}
    for _ in range(400):
        schema["example"] = [schema["example"]]
        schema = {"items": schema, "example": schema["example"]}
    source = document(components={"schemas": {"A": schema}})
    spec = cicerone.parse_dict(source)
    assert spec.problems
    assert spec.to_dict() == source


def test_a_document_that_contains_itself() -> None:
    document = "openapi: 3.1.0\ninfo: {title: t, version: '1'}\ncomponents: {schemas: {A: &a {items: *a}}}"
    spec = cicerone.parse_text(document)
    assert spec.problems


def test_a_file_that_is_not_utf_8(tmp_path: pathlib.Path) -> None:
    path = tmp_path / "a.yaml"
    path.write_bytes("info: \u00e9".encode("latin-1"))
    with pytest.raises(cicerone.ParseError):
        cicerone.parse_file(path)
