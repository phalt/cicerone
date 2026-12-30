"""The root of a document, and the questions that need the whole document."""

from __future__ import annotations

import dataclasses
import functools
import typing

import pydantic
from pydantic import Field

from cicerone import errors, models, pointers, repair

Target = typing.TypeVar("Target", bound=models.Node)


@dataclasses.dataclass(frozen=True, slots=True)
class Endpoint:
    """One operation, with everything that applies to it."""

    path: str
    method: str
    operation: models.Operation
    # References are followed, except one that has no target
    parameters: list[models.Parameter]
    security: list[models.SecurityRequirement]
    servers: list[models.Server]


class OpenAPI(models.Node):
    """An OpenAPI document."""

    openapi: str
    info: models.Info
    self_: str | None = Field(None, alias="$self")
    json_schema_dialect: str | None = Field(None, alias="jsonSchemaDialect")
    servers: list[models.Server] = Field(default_factory=list)
    paths: models.Paths = Field(default_factory=models.Paths)
    webhooks: dict[str, models.PathItem] = Field(default_factory=dict)
    components: models.Components = Field(default_factory=models.Components)
    security: list[models.SecurityRequirement] = Field(default_factory=list)
    tags: list[models.Tag] = Field(default_factory=list)
    external_docs: models.ExternalDocumentation | None = Field(None, alias="externalDocs")

    # Values that no model could hold, in the order that the parser removed them
    _removed: list[repair.Removed] = pydantic.PrivateAttr(default_factory=list)

    def to_dict(self) -> dict[str, typing.Any]:
        """The document. It is equal to the source, also when the source has mistakes."""
        data = super().to_dict()
        repair.restore(data, self._removed)
        return data

    @functools.cached_property
    def problems(self) -> list[errors.Problem]:
        """Values that OpenAPI does not permit, required fields that are missing, and references with no target."""
        found = [each.problem() for each in self._removed]
        for pointer, node in self.walk():
            if (ref := pointers.ref_of(node)) is not None:
                try:
                    self.deref(node)
                except errors.RefError as error:
                    found.append(errors.Problem(pointer, str(error), ref))
            elif (required := _REQUIRED.get(type(node))) and self.openapi.startswith(required[1]):
                name = required[0]
                if name not in node.model_fields_set:
                    found.append(errors.Problem(pointer, f"`{name}` is missing", None))
        return found

    @functools.cached_property
    def _gaps(self) -> pointers.Gaps:
        return pointers.gaps(each.location for each in self._removed)

    def walk(self) -> typing.Iterator[tuple[str, models.Node]]:
        """Each object in the document, with its JSON pointer. It does not follow references."""
        return ((pointers.join(where), node) for where, node in pointers.walk(self, self._gaps))

    def resolve(self, ref: str, type_: type[Target]) -> Target | bool:
        """The object that a reference such as ``#/components/schemas/User`` points to.

        ``type_`` is the type that you expect. The result can only be a boolean if ``type_`` is Schema.
        """
        seen = []
        while True:
            if ref in seen:
                raise errors.RefError(f"{ref} is a loop")
            seen.append(ref)
            node = pointers.find(self, ref, type_, self._gaps)
            following = pointers.ref_of(node)
            if following is None:
                return node
            ref = following

    @typing.overload
    def deref(self, node: bool) -> bool: ...
    @typing.overload
    def deref(self, node: models.Schema) -> models.Schema | bool: ...
    @typing.overload
    def deref(self, node: Target) -> Target: ...
    def deref(self, node: typing.Any) -> typing.Any:
        """The object itself, or the object that its ``$ref`` points to."""
        ref = pointers.ref_of(node)
        return node if ref is None else self.resolve(ref, type(node))

    def component_name(self, ref: str, type_: type[models.Referenceable] = models.Schema) -> tuple[str, str] | None:
        """The component that a reference points to, such as ``("schemas", "User")``. None if it has no name.

        A reference to part of another object can point to one more reference. The first name wins.
        """
        seen: list[str] = []
        while ref not in seen:
            seen.append(ref)
            parts = pointers.split(ref) if ref.startswith("#/") else []
            if len(parts) == 3 and parts[0] == "components":
                return parts[1], parts[2]
            try:
                following = pointers.ref_of(pointers.find(self, ref, type_, self._gaps))
            except errors.RefError:
                return None
            if following is None:
                return None
            ref = following
        return None

    def is_nullable(self, schema: models.Schema | bool) -> bool:
        """True if the schema itself says that null is permitted. It does not follow a ``$ref``."""
        if isinstance(schema, bool):
            return schema
        if schema.ref is not None and self.openapi.startswith("3.0"):
            # OpenAPI 3.0: "This object cannot be extended with additional properties
            # and any properties added SHALL be ignored."
            return False
        members = [member for member in schema.any_of + schema.one_of if isinstance(member, models.Schema)]
        return schema.nullable or "null" in schema.types or any("null" in member.types for member in members)

    def operations(self) -> typing.Iterator[Endpoint]:
        """Each operation under ``paths``."""
        for path, item in self.paths.items():
            # Fields next to a $ref come first, because they are closer to the path
            target = self._follow(item)
            items = [item] if target is item else [item, target]
            shared = [parameter for each in reversed(items) for parameter in each.parameters]
            servers = next((each.servers for each in items if each.servers), self.servers)
            done = set()
            for method, operation in [pair for each in items for pair in each.operations.items()]:
                if method in done:
                    continue
                done.add(method)
                parameters: dict[tuple[str, str], models.Parameter] = {}
                for parameter in map(self._follow, [*shared, *operation.parameters]):
                    # A reference with no target has no name. Its text keeps it separate from others.
                    parameters[parameter.name or f"{parameter.ref}", parameter.in_] = parameter
                yield Endpoint(
                    path=path,
                    method=method,
                    operation=operation,
                    parameters=list(parameters.values()),
                    security=self.security if operation.security is None else operation.security,
                    servers=operation.servers or servers,
                )

    def _follow(self, node: Target) -> Target:
        try:
            return self.deref(node)
        except errors.RefError:
            return node


# Required fields that a parser can do without: the name, and the versions that require it
_REQUIRED: dict[type[models.Node], tuple[str, tuple[str, ...]]] = {
    OpenAPI: ("paths", ("3.0",)),
    models.Operation: ("responses", ("3.0",)),
    models.RequestBody: ("content", ("3.",)),
    models.Response: ("description", ("3.0", "3.1")),
    models.SecurityScheme: ("type", ("3.",)),
}
