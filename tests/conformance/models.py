"""How each OpenAPI object maps onto cicerone's models, for the conformance tests.

This is the explicit mapping table the field-coverage test checks against.
Keep it honest: an object cicerone does not model yet maps to None, so its
fields show up as gaps instead of passing silently.
"""

from __future__ import annotations

import typing

import pydantic

import cicerone

# Objects with a model class whose wire field names come from model aliases
MODELS: dict[str, type[pydantic.BaseModel] | None] = {
    "OpenAPI Object": cicerone.OpenAPI,
    "Info Object": cicerone.Info,
    "Contact Object": cicerone.Contact,
    "License Object": cicerone.License,
    "Server Object": cicerone.Server,
    "Server Variable Object": cicerone.ServerVariable,
    "Components Object": cicerone.Components,
    "Paths Object": cicerone.Paths,
    "Path Item Object": cicerone.PathItem,
    "Operation Object": cicerone.Operation,
    "External Documentation Object": cicerone.ExternalDocumentation,
    "Parameter Object": cicerone.Parameter,
    "Request Body Object": cicerone.RequestBody,
    "Media Type Object": cicerone.MediaType,
    "Encoding Object": cicerone.Encoding,
    "Response Object": cicerone.Response,
    "Callback Object": cicerone.Callback,
    "Example Object": cicerone.Example,
    "Link Object": cicerone.Link,
    "Header Object": cicerone.Header,
    "Tag Object": cicerone.Tag,
    "Reference Object": None,
    "Schema Object": cicerone.Schema,
    "Discriminator Object": cicerone.Discriminator,
    "Security Scheme Object": cicerone.SecurityScheme,
    "OAuth Flows Object": cicerone.OAuthFlows,
    "OAuth Flow Object": cicerone.OAuthFlow,
    "XML Object": cicerone.XML,
    "Responses Object": cicerone.Responses,
    # dict[str, list[str]]
    "Security Requirement Object": None,
}

# Fields covered by something other than a same-named model field. Each entry
# says what covers it; keep this list short and justified.
COVERED_ELSEWHERE: dict[tuple[str, str], str] = {
    ("Responses Object", "default"): 'responses["default"]',
    # Every object that can be a reference has these fields itself
    ("Reference Object", "$ref"): "Referenceable.ref",
    ("Reference Object", "summary"): "the summary of the object",
    ("Reference Object", "description"): "the description of the object",
}


def wire_names(model: type[pydantic.BaseModel]) -> set[str]:
    """Every name a model field accepts from the wire: its alias if any, else its name."""
    return {info.alias or name for name, info in model.model_fields.items()}


def is_field_covered(object_name: str, field: str) -> bool:
    if (object_name, field) in COVERED_ELSEWHERE:
        return True
    model = MODELS.get(object_name)
    return model is not None and field in wire_names(model)


_SECURITY_REQUIREMENT = pydantic.TypeAdapter(dict[str, list[str]])

# Sections whose examples show some other object using this one: the
# Discriminator and XML sections illustrate them with Schema Objects
EXAMPLE_OBJECT: dict[str, str] = {
    "Discriminator Object": "Schema Object",
    "XML Object": "Schema Object",
}

# The spec often shows an example wrapped in the key it lives under in its
# parent (``servers: [...]``, ``"components": {...}``). Unwrapping maps that
# key to the object it holds: "one" holds a single object, "many" holds a list
# or a name map of them (``parameters`` is a list in an operation, a map in
# components).
Container = typing.Literal["one", "many"]
CONTAINER_KEYS: dict[str, tuple[str, Container]] = {
    "info": ("Info Object", "one"),
    "servers": ("Server Object", "many"),
    "components": ("Components Object", "one"),
    "paths": ("Paths Object", "one"),
    "tags": ("Tag Object", "many"),
    "security": ("Security Requirement Object", "many"),
    "externalDocs": ("External Documentation Object", "one"),
    "parameters": ("Parameter Object", "many"),
    "requestBody": ("Request Body Object", "one"),
    "responses": ("Responses Object", "one"),
    "callbacks": ("Callback Object", "many"),
    "content": ("Media Type Object", "many"),
    "headers": ("Header Object", "many"),
    "links": ("Link Object", "many"),
    "examples": ("Example Object", "many"),
    "schemas": ("Schema Object", "many"),
    "securitySchemes": ("Security Scheme Object", "many"),
}


def parse(object_name: str, data: typing.Any) -> str | None:
    """Why data is not a valid object that gives back its source, or None if it is."""
    if object_name == "OpenAPI Object":
        spec = cicerone.parse_dict(data)
        # The examples of `$self` refer to other documents, and to anchors
        if wrong := [each for each in spec.problems if "does not load" not in each.message]:
            return str(wrong[0])
        result = spec.to_dict()
    elif model := MODELS[object_name]:
        result = typing.cast("cicerone.Node", model.model_validate(data)).to_dict()
    elif object_name == "Security Requirement Object":
        result = _SECURITY_REQUIREMENT.validate_python(data)
    else:
        # A reference is valid in the place of many objects. A schema is one of them.
        result = cicerone.Schema.model_validate(data).to_dict()
    return None if result == data else "does not give back its source"
