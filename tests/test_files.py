from __future__ import annotations

import typing

import pytest
import yaml

import cicerone

if typing.TYPE_CHECKING:
    import pathlib

Write = typing.Callable[..., "pathlib.Path"]


@pytest.fixture
def write(tmp_path: pathlib.Path) -> Write:
    """Write files below api/, and return the path of the first one."""

    def write(**files: typing.Any) -> pathlib.Path:
        paths = []
        for name, content in files.items():
            path = tmp_path / "api" / f"{name.replace('__', '/')}.yaml"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content if isinstance(content, str) else yaml.safe_dump(content))
            paths.append(path)
        return paths[0]

    return write


def root(**schemas: typing.Any) -> dict[str, typing.Any]:
    return {"openapi": "3.0.3", "info": {"title": "t", "version": "1"}, "paths": {}, "components": {"schemas": schemas}}


def ref(target: str) -> dict[str, str]:
    return {"$ref": target}


def test_targets_become_components(write: Write) -> None:
    path = write(
        root=root(A={"properties": {"pet": ref("schemas/pet.yaml"), "size": ref("./common.yaml#/sizes/Big")}}),
        # References in another file are relative to that file, and "#" is that file
        schemas__pet={
            "properties": {"owner": ref("owner.yaml"), "size": ref("../common.yaml#/sizes/Big"), "me": ref("#")}
        },
        schemas__owner={"type": "object", "properties": {"a": ref("../root.yaml#/components/schemas/A")}},
        common={"sizes": {"Big": ref("#/sizes/Any"), "Any": {"type": "integer"}}},
    )
    spec: typing.Any = cicerone.parse_file(path, strict=True)
    schemas = spec.components.schemas
    assert sorted(schemas) == ["A", "Any", "Big", "owner", "pet"]
    assert schemas["A"].properties["pet"].ref == "#/components/schemas/pet"
    assert schemas["pet"].properties["me"].ref == "#/components/schemas/pet"
    assert schemas["owner"].properties["a"].ref == "#/components/schemas/A"
    assert spec.deref(schemas["pet"].properties["size"]).type == "integer"


def test_each_target_has_the_type_of_its_place(write: Write) -> None:
    document = root()
    document["paths"] = {"/a": ref("paths/a.yaml")}
    path = write(
        root=document,
        paths__a={"get": {"parameters": [ref("../limit.yaml")], "responses": {"200": ref("../ok.yaml")}}},
        limit={"name": "limit", "in": "query"},
        ok={"description": "ok"},
    )
    spec: typing.Any = cicerone.parse_file(path, strict=True)
    (endpoint,) = spec.operations()
    assert endpoint.parameters[0].name == "limit"
    assert spec.deref(endpoint.operation.responses["200"]).description == "ok"
    assert list(spec.components.path_items) == ["a"]


def test_names_that_are_taken(write: Write) -> None:
    path = write(
        root=root(pet={"title": "root"}, A={"items": ref("one/pet.yaml")}, B={"items": ref("two/pet.yaml")}),
        one__pet={"title": "one"},
        two__pet={"title": "two"},
    )
    schemas: typing.Any = cicerone.parse_file(path).components.schemas
    assert {name: schemas[name].title for name in schemas if name.startswith("pet")} == {
        "pet": "root",
        "pet_2": "one",
        "pet_3": "two",
    }


def test_discriminator_mapping(write: Write) -> None:
    kind = {"propertyName": "kind", "mapping": {"cat": "cat.yaml", "dog": "#/components/schemas/Dog", "cow": "Cow"}}
    path = write(root=root(Dog={}, Cow={}, A={"oneOf": [ref("cat.yaml")], "discriminator": kind}), cat={"title": "cat"})
    schemas: typing.Any = cicerone.parse_file(path, strict=True).components.schemas
    assert schemas["A"].discriminator.mapping == {
        "cat": "#/components/schemas/cat",
        "dog": "#/components/schemas/Dog",
        "cow": "Cow",
    }


def test_references_in_example_data_are_not_followed(write: Write) -> None:
    example = ref("pet.yaml")
    path = write(root=root(A={"example": example}), pet={"title": "pet"})
    schemas: typing.Any = cicerone.parse_file(path).components.schemas
    assert (list(schemas), schemas["A"].example) == (["A"], example)


@pytest.mark.parametrize(
    "target",
    [
        "../secret.yaml",
        "gone.yaml",
        "https://example.com/a.yaml",
        "broken.yaml",
        "ok.yaml#/no",
        "ok.yaml#anchor",
        "ok.yaml#/allOf/-1",
        "//[x/a.yaml",
        "a\0.yaml",
    ],
)
def test_what_is_not_loaded_is_a_problem(write: Write, tmp_path: pathlib.Path, target: str) -> None:
    path = write(root=root(A=ref(target)), broken="a: [", ok={"title": "ok", "allOf": [{}]})
    (tmp_path / "secret.yaml").write_text("title: secret")
    spec = cicerone.parse_file(path)
    assert [(problem.pointer, problem.value) for problem in spec.problems] == [("#/components/schemas/A", target)]
    assert spec.to_dict() == root(A=ref(target))


def test_a_link_cannot_leave_the_folder(write: Write, tmp_path: pathlib.Path) -> None:
    path = write(root=root(A=ref("link.yaml")))
    (tmp_path / "secret.yaml").write_text("title: secret")
    (path.parent / "link.yaml").symlink_to(tmp_path / "secret.yaml")
    assert len(cicerone.parse_file(path).problems) == 1


def test_mistakes_in_another_file_are_kept(write: Write) -> None:
    pet = {"required": True, "allOf": [5, ref("owner.yaml")], "title": "pet"}
    path = write(root=root(A=ref("pet.yaml")), pet=pet, owner={"title": "owner"})
    spec = cicerone.parse_file(path)
    assert {problem.pointer for problem in spec.problems} == {
        "#/components/schemas/A/required",
        "#/components/schemas/A/allOf/0",
    }
    assert spec.to_dict()["components"]["schemas"]["A"] == {
        **pet,
        "allOf": [5, ref("#/components/schemas/owner")],
    }


def test_a_target_that_is_not_an_object(write: Write) -> None:
    path = write(root=root(A=ref("yes.yaml"), B=ref("list.yaml")), yes="true", list="[1]")
    spec: typing.Any = cicerone.parse_file(path)
    assert spec.deref(spec.components.schemas["A"]) is True
    assert "#/components/schemas/B" in [problem.pointer for problem in spec.problems]


def test_a_target_that_cannot_be_used(write: Write) -> None:
    document = root()
    document["paths"] = {"/a": {"get": {"parameters": [ref("nameless.yaml")]}}}
    spec = cicerone.parse_file(write(root=document, nameless={"in": "query"}))
    assert "#/components/parameters/nameless" in [problem.pointer for problem in spec.problems]


def test_swagger_with_files_is_refused(write: Write) -> None:
    with pytest.raises(cicerone.UnsupportedVersionError):
        cicerone.parse_file(write(root={"swagger": "2.0", "definitions": {"A": ref("a.yaml")}}))


def test_components_that_are_only_a_reference_keep_their_names(write: Write) -> None:
    path = write(
        root=root(User=ref("user.yaml"), Pet=ref("pet.yaml"), Zed=ref("pet.yaml")),
        user={"title": "user", "properties": {"pet": ref("pet.yaml")}},
        pet={"title": "pet", "properties": {"owner": ref("user.yaml")}},
    )
    spec: typing.Any = cicerone.parse_file(path, strict=True)
    schemas = spec.components.schemas
    assert sorted(schemas) == ["Pet", "User", "Zed"]
    assert schemas["User"].properties["pet"].ref == schemas["Zed"].ref == "#/components/schemas/Pet"
    assert schemas["Pet"].properties["owner"].ref == "#/components/schemas/User"


@pytest.mark.parametrize("components", [None, {"schemas": None}])
def test_empty_components(write: Write, components: typing.Any) -> None:
    document = {**root(), "components": components, "paths": {"/a": ref("a.yaml")}}
    path = write(root=document, a={"get": {"responses": {"200": {"description": "ok"}}}})
    assert [endpoint.path for endpoint in cicerone.parse_file(path).operations()] == ["/a"]
