"""The OpenAPI 3.0, 3.1 and 3.2 objects.

Each class is one object from the specification, with every field of every
version. The aliases are the names in the document. There is no parsing code
here: Pydantic does it.

An absent field has the default that the specification gives it, or None.
``to_dict`` writes only the fields that were in the document.
"""

from __future__ import annotations

import functools
import typing

import pydantic
from pydantic import Field

T = typing.TypeVar("T")
Number = int | float
SecurityRequirement = dict[str, list[str]]


@functools.cache
def _python_names(model: type[Node]) -> dict[str, str]:
    """The fields that have another name in the document, such as ``read_only`` for ``readOnly``."""
    return {name: field.alias for name, field in model.model_fields.items() if field.alias}


class Node(pydantic.BaseModel):
    """What all objects share."""

    # strict: "true" is not a boolean. A silent conversion would change the document.
    model_config = pydantic.ConfigDict(
        extra="allow", strict=True, frozen=True, defer_build=True, protected_namespaces=()
    )

    @pydantic.model_validator(mode="wrap")
    @classmethod
    def _set_by_document_name(cls, data: typing.Any, handler: typing.Any) -> typing.Self:
        """Pydantic takes a key ``read_only`` as proof that ``readOnly`` was in the document. Correct that."""
        node = handler(data)
        if isinstance(data, dict) and not (names := _python_names(cls)).keys().isdisjoint(data):
            node.__pydantic_fields_set__.difference_update(
                name for name, alias in names.items() if name in data and alias not in data
            )
        return node

    @property
    def extensions(self) -> dict[str, typing.Any]:
        """The ``x-`` fields."""
        return {key: value for key, value in (self.model_extra or {}).items() if key.startswith("x-")}

    def to_dict(self) -> dict[str, typing.Any]:
        """The object as it was in the document."""
        return self.model_dump(by_alias=True, exclude_unset=True)

    def __repr__(self) -> str:
        parts = []
        for name in type(self).model_fields:
            if name in self.model_fields_set:
                value = getattr(self, name)
                if isinstance(value, Node):
                    parts.append(f"{name}={type(value).__name__}(...)")
                elif isinstance(value, dict | list) and len(value) > 3:
                    parts.append(f"{name}=<{len(value)} items>")
                else:
                    parts.append(f"{name}={value!r}")
        return f"{type(self).__name__}({', '.join(parts)})"

    __str__ = __repr__


class Referenceable(Node):
    """An object that can be a ``$ref`` to another object of the same type."""

    ref: str | None = Field(None, alias="$ref")


class Map(Node, typing.Generic[T]):
    """An object whose keys are data, such as paths or status codes. Use it as a dictionary."""

    # The alias identifies this level in error locations
    entries: dict[str, T] = Field(default_factory=dict, alias="\0entries")

    @classmethod
    def _is_field(cls, key: str) -> bool:
        return key.startswith("x-")

    @pydantic.model_validator(mode="before")
    @classmethod
    def _split(cls, data: typing.Any) -> typing.Any:
        if not isinstance(data, dict):
            return data
        fields = {key: value for key, value in data.items() if cls._is_field(key)}
        return {"\0entries": {key: value for key, value in data.items() if key not in fields}, **fields}

    @pydantic.model_serializer(mode="wrap")
    def _join(self, handler: pydantic.SerializerFunctionWrapHandler) -> dict[str, typing.Any]:
        data = handler(self)
        return {**data.pop("\0entries", {}), **data}

    def __getitem__(self, key: str) -> T:
        return self.entries[key]

    def __contains__(self, key: object) -> bool:
        return key in self.entries

    def __iter__(self) -> typing.Iterator[str]:  # ty: ignore[invalid-method-override]
        return iter(self.entries)

    def __len__(self) -> int:
        return len(self.entries)

    def get(self, key: str) -> T | None:
        return self.entries.get(key)

    def keys(self) -> typing.KeysView[str]:
        return self.entries.keys()

    def values(self) -> typing.ValuesView[T]:
        return self.entries.values()

    def items(self) -> typing.ItemsView[str, T]:
        return self.entries.items()


class ExternalDocumentation(Node):
    url: str
    description: str | None = None


class Contact(Node):
    name: str | None = None
    url: str | None = None
    email: str | None = None


class License(Node):
    name: str
    identifier: str | None = None
    url: str | None = None


class Info(Node):
    title: str
    version: str
    summary: str | None = None
    description: str | None = None
    terms_of_service: str | None = Field(None, alias="termsOfService")
    contact: Contact | None = None
    license: License | None = None


class ServerVariable(Node):
    default: str
    enum: list[str] = Field(default_factory=list)
    description: str | None = None


class Server(Node):
    url: str
    name: str | None = None
    description: str | None = None
    variables: dict[str, ServerVariable] = Field(default_factory=dict)


class XML(Node):
    name: str | None = None
    namespace: str | None = None
    prefix: str | None = None
    attribute: bool = False
    wrapped: bool = False
    node_type: str | None = Field(None, alias="nodeType")


class Discriminator(Node):
    property_name: str = Field(alias="propertyName")
    mapping: dict[str, str] = Field(default_factory=dict)
    default_mapping: str | None = Field(None, alias="defaultMapping")


# The tags select one branch of the union, so an error is about that branch only.
# "\0" separates a tag from the keys of the document in an error location.
_SCHEMA, _BOOLEAN = "\0schema", "\0boolean"
AnySchema = typing.Annotated[
    typing.Annotated["Schema", pydantic.Tag(_SCHEMA)] | typing.Annotated[bool, pydantic.Tag(_BOOLEAN)],
    pydantic.Discriminator(lambda value: _BOOLEAN if isinstance(value, bool) else _SCHEMA),
]


class Schema(Referenceable):
    """A JSON Schema. Where a schema is permitted, ``True`` and ``False`` are too."""

    # Identity
    id_: str | None = Field(None, alias="$id")
    dialect: str | None = Field(None, alias="$schema")
    vocabulary: dict[str, bool] = Field(default_factory=dict, alias="$vocabulary")
    anchor: str | None = Field(None, alias="$anchor")
    dynamic_anchor: str | None = Field(None, alias="$dynamicAnchor")
    dynamic_ref: str | None = Field(None, alias="$dynamicRef")
    comment: str | None = Field(None, alias="$comment")
    defs: dict[str, AnySchema] = Field(default_factory=dict, alias="$defs")
    # Value
    type: str | list[str] | None = None
    format: str | None = None
    enum: list[typing.Any] | None = None
    const: typing.Any = None
    default: typing.Any = None
    # Description
    title: str | None = None
    description: str | None = None
    example: typing.Any = None
    examples: list[typing.Any] = Field(default_factory=list)
    deprecated: bool = False
    nullable: bool = False
    read_only: bool = Field(False, alias="readOnly")
    write_only: bool = Field(False, alias="writeOnly")
    external_docs: ExternalDocumentation | None = Field(None, alias="externalDocs")
    # Composition
    all_of: list[AnySchema] = Field(default_factory=list, alias="allOf")
    any_of: list[AnySchema] = Field(default_factory=list, alias="anyOf")
    one_of: list[AnySchema] = Field(default_factory=list, alias="oneOf")
    not_: AnySchema | None = Field(None, alias="not")
    if_: AnySchema | None = Field(None, alias="if")
    then: AnySchema | None = None
    else_: AnySchema | None = Field(None, alias="else")
    discriminator: Discriminator | None = None
    # Objects
    properties: dict[str, AnySchema] = Field(default_factory=dict)
    required: list[str] = Field(default_factory=list)
    pattern_properties: dict[str, AnySchema] = Field(default_factory=dict, alias="patternProperties")
    additional_properties: AnySchema | None = Field(None, alias="additionalProperties")
    unevaluated_properties: AnySchema | None = Field(None, alias="unevaluatedProperties")
    property_names: AnySchema | None = Field(None, alias="propertyNames")
    dependent_required: dict[str, list[str]] = Field(default_factory=dict, alias="dependentRequired")
    dependent_schemas: dict[str, AnySchema] = Field(default_factory=dict, alias="dependentSchemas")
    min_properties: int | None = Field(None, alias="minProperties")
    max_properties: int | None = Field(None, alias="maxProperties")
    # Arrays
    items: AnySchema | None = None
    prefix_items: list[AnySchema] = Field(default_factory=list, alias="prefixItems")
    unevaluated_items: AnySchema | None = Field(None, alias="unevaluatedItems")
    contains: AnySchema | None = None
    min_contains: int | None = Field(None, alias="minContains")
    max_contains: int | None = Field(None, alias="maxContains")
    min_items: int | None = Field(None, alias="minItems")
    max_items: int | None = Field(None, alias="maxItems")
    unique_items: bool = Field(False, alias="uniqueItems")
    # Numbers. The exclusive limits are booleans in 3.0, and numbers after that.
    minimum: Number | None = None
    maximum: Number | None = None
    exclusive_minimum: bool | Number | None = Field(None, alias="exclusiveMinimum")
    exclusive_maximum: bool | Number | None = Field(None, alias="exclusiveMaximum")
    multiple_of: Number | None = Field(None, alias="multipleOf")
    # Strings
    min_length: int | None = Field(None, alias="minLength")
    max_length: int | None = Field(None, alias="maxLength")
    pattern: str | None = None
    content_encoding: str | None = Field(None, alias="contentEncoding")
    content_media_type: str | None = Field(None, alias="contentMediaType")
    content_schema: AnySchema | None = Field(None, alias="contentSchema")
    xml: XML | None = None

    @property
    def types(self) -> list[str]:
        """``type`` as a list. It is empty when there is no ``type``."""
        return [self.type] if isinstance(self.type, str) else list(self.type or [])

    @property
    def has_const(self) -> bool:
        """True if ``const`` is in the document, also when it is null."""
        return "const" in self.model_fields_set

    @property
    def has_default(self) -> bool:
        """True if ``default`` is in the document, also when it is null."""
        return "default" in self.model_fields_set


class Example(Referenceable):
    summary: str | None = None
    description: str | None = None
    value: typing.Any = None
    external_value: str | None = Field(None, alias="externalValue")
    data_value: typing.Any = Field(None, alias="dataValue")
    serialized_value: str | None = Field(None, alias="serializedValue")


class Encoding(Node):
    content_type: str | None = Field(None, alias="contentType")
    headers: dict[str, Header] = Field(default_factory=dict)
    style: str | None = None
    explode: bool | None = None
    allow_reserved: bool = Field(False, alias="allowReserved")
    encoding: dict[str, Encoding] = Field(default_factory=dict)
    prefix_encoding: list[Encoding] = Field(default_factory=list, alias="prefixEncoding")
    item_encoding: Encoding | None = Field(None, alias="itemEncoding")


class MediaType(Referenceable):
    schema_: AnySchema | None = Field(None, alias="schema")
    item_schema: AnySchema | None = Field(None, alias="itemSchema")
    example: typing.Any = None
    examples: dict[str, Example] = Field(default_factory=dict)
    encoding: dict[str, Encoding] = Field(default_factory=dict)
    prefix_encoding: list[Encoding] = Field(default_factory=list, alias="prefixEncoding")
    item_encoding: Encoding | None = Field(None, alias="itemEncoding")


class _SchemaOrContent(Referenceable):
    """What a parameter and a header share."""

    description: str | None = None
    required: bool = False
    deprecated: bool = False
    style: str | None = None
    explode: bool | None = None
    schema_: AnySchema | None = Field(None, alias="schema")
    content: dict[str, MediaType] = Field(default_factory=dict)
    example: typing.Any = None
    examples: dict[str, Example] = Field(default_factory=dict)


class Header(_SchemaOrContent):
    pass


class Parameter(_SchemaOrContent):
    # Empty for a $ref. `name` can be empty for a querystring too, as in the examples of OpenAPI 3.2.
    name: str = ""
    in_: str = Field("", alias="in")
    allow_empty_value: bool = Field(False, alias="allowEmptyValue")
    allow_reserved: bool = Field(False, alias="allowReserved")

    @pydantic.model_validator(mode="after")
    def _needs_a_name(self) -> typing.Self:
        if self.ref is None and not (self.in_ and (self.name or self.in_ == "querystring")):
            raise ValueError("A parameter needs `name` and `in`, or a `$ref`")
        return self


class RequestBody(Referenceable):
    description: str | None = None
    content: dict[str, MediaType] = Field(default_factory=dict)
    required: bool = False


class Link(Referenceable):
    operation_ref: str | None = Field(None, alias="operationRef")
    operation_id: str | None = Field(None, alias="operationId")
    parameters: dict[str, typing.Any] = Field(default_factory=dict)
    request_body: typing.Any = Field(None, alias="requestBody")
    description: str | None = None
    server: Server | None = None


class Response(Referenceable):
    summary: str | None = None
    description: str | None = None
    headers: dict[str, Header] = Field(default_factory=dict)
    content: dict[str, MediaType] = Field(default_factory=dict)
    links: dict[str, Link] = Field(default_factory=dict)


class Responses(Map[Response]):
    """Responses by status code, such as ``"200"``, ``"4XX"`` or ``"default"``."""


class Callback(Map["PathItem"], Referenceable):
    """Path items by runtime expression."""

    @classmethod
    def _is_field(cls, key: str) -> bool:
        return key == "$ref" or key.startswith("x-")


class Operation(Node):
    tags: list[str] = Field(default_factory=list)
    summary: str | None = None
    description: str | None = None
    external_docs: ExternalDocumentation | None = Field(None, alias="externalDocs")
    operation_id: str | None = Field(None, alias="operationId")
    parameters: list[Parameter] = Field(default_factory=list)
    request_body: RequestBody | None = Field(None, alias="requestBody")
    responses: Responses = Field(default_factory=Responses)
    callbacks: dict[str, Callback] = Field(default_factory=dict)
    deprecated: bool = False
    # None: the security of the document applies. []: no security.
    security: list[SecurityRequirement] | None = None
    servers: list[Server] = Field(default_factory=list)


METHODS = ("get", "post", "put", "patch", "delete", "options", "head", "trace", "query")


class PathItem(Referenceable):
    summary: str | None = None
    description: str | None = None
    get: Operation | None = None
    put: Operation | None = None
    post: Operation | None = None
    delete: Operation | None = None
    options: Operation | None = None
    head: Operation | None = None
    patch: Operation | None = None
    trace: Operation | None = None
    query: Operation | None = None
    additional_operations: dict[str, Operation] = Field(default_factory=dict, alias="additionalOperations")
    servers: list[Server] = Field(default_factory=list)
    parameters: list[Parameter] = Field(default_factory=list)

    @property
    def operations(self) -> dict[str, Operation]:
        """Operations by HTTP method, as it is sent: ``"GET"``."""
        named = {method.upper(): getattr(self, method) for method in METHODS}
        return {method: operation for method, operation in named.items() if operation} | self.additional_operations


class Paths(Map[PathItem]):
    """Path items by path."""


class OAuthFlow(Node):
    scopes: dict[str, str]
    authorization_url: str | None = Field(None, alias="authorizationUrl")
    device_authorization_url: str | None = Field(None, alias="deviceAuthorizationUrl")
    token_url: str | None = Field(None, alias="tokenUrl")
    refresh_url: str | None = Field(None, alias="refreshUrl")


class OAuthFlows(Node):
    implicit: OAuthFlow | None = None
    password: OAuthFlow | None = None
    client_credentials: OAuthFlow | None = Field(None, alias="clientCredentials")
    authorization_code: OAuthFlow | None = Field(None, alias="authorizationCode")
    device_authorization: OAuthFlow | None = Field(None, alias="deviceAuthorization")


class SecurityScheme(Referenceable):
    type: str | None = None
    description: str | None = None
    name: str | None = None
    in_: str | None = Field(None, alias="in")
    scheme: str | None = None
    bearer_format: str | None = Field(None, alias="bearerFormat")
    flows: OAuthFlows | None = None
    open_id_connect_url: str | None = Field(None, alias="openIdConnectUrl")
    oauth2_metadata_url: str | None = Field(None, alias="oauth2MetadataUrl")
    deprecated: bool = False


class Components(Node):
    schemas: dict[str, AnySchema] = Field(default_factory=dict)
    responses: dict[str, Response] = Field(default_factory=dict)
    parameters: dict[str, Parameter] = Field(default_factory=dict)
    examples: dict[str, Example] = Field(default_factory=dict)
    request_bodies: dict[str, RequestBody] = Field(default_factory=dict, alias="requestBodies")
    headers: dict[str, Header] = Field(default_factory=dict)
    security_schemes: dict[str, SecurityScheme] = Field(default_factory=dict, alias="securitySchemes")
    links: dict[str, Link] = Field(default_factory=dict)
    callbacks: dict[str, Callback] = Field(default_factory=dict)
    path_items: dict[str, PathItem] = Field(default_factory=dict, alias="pathItems")
    media_types: dict[str, MediaType] = Field(default_factory=dict, alias="mediaTypes")


class Tag(Node):
    name: str
    summary: str | None = None
    description: str | None = None
    external_docs: ExternalDocumentation | None = Field(None, alias="externalDocs")
    parent: str | None = None
    kind: str | None = None
