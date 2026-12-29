"""JSON pointers (RFC 6901), as URI fragments."""

from __future__ import annotations

import functools
import typing
from urllib import parse

import pydantic

from cicerone import errors, models

Location = tuple[str | int, ...]
_ENTRIES = "\0entries"


def escape(part: str | int) -> str:
    return str(part).replace("~", "~0").replace("/", "~1").replace("%", "%25")


def join(location: Location) -> str:
    return "#" + "".join(f"/{escape(part)}" for part in location)


def split(ref: str) -> list[str]:
    """The keys in ``#/a/b``."""
    fragment = parse.unquote(ref.removeprefix("#").removeprefix("/"))
    return [part.replace("~1", "/").replace("~0", "~") for part in fragment.split("/")]


@functools.cache
def field_names(model: type[models.Node]) -> dict[str, str]:
    """Attribute names by the name in the document."""
    return {field.alias or name: name for name, field in model.model_fields.items()}


def walk(value: typing.Any, location: Location = ()) -> typing.Iterator[tuple[Location, models.Node]]:
    """Each typed object in a value. Free data, such as an example, has none."""
    if isinstance(value, models.Node):
        yield location, value
        names = field_names(type(value))
        for alias, name in names.items():
            child = getattr(value, name)
            if child and isinstance(child, models.Node | dict | list):
                yield from walk(child, location if alias == _ENTRIES else (*location, alias))
    elif isinstance(value, dict):
        for key, child in value.items():
            if isinstance(child, models.Node | dict | list):
                yield from walk(child, (*location, key))
    else:
        for index, child in enumerate(value):
            if isinstance(child, models.Node | dict | list):
                yield from walk(child, (*location, index))


def _step(value: typing.Any, part: str) -> typing.Any:
    if isinstance(value, models.Map) and part in value.entries:
        return value.entries[part]
    if isinstance(value, models.Node):
        name = field_names(type(value)).get(part)
        if name is None or part == _ENTRIES:
            return (value.model_extra or {})[part]
        if name not in value.model_fields_set:
            raise KeyError(part)
        return getattr(value, name)
    if isinstance(value, dict):
        return value[part]
    if isinstance(value, list) and part.isdecimal():
        return value[int(part)]
    raise KeyError(part)


def find(root: models.Node, ref: str, type_: type[models.Node]) -> typing.Any:
    """The object of type ``type_`` at a pointer. It follows no references."""
    if not ref.startswith("#/"):
        what = "an anchor" if ref.startswith("#") else "another document"
        raise errors.RefError(f"{ref} points to {what}, which cicerone does not load")
    value: typing.Any = root
    try:
        for part in split(ref):
            value = _step(value, part)
    except LookupError:
        raise errors.RefError(f"{ref} does not exist") from None
    if isinstance(value, type_) or (type_ is models.Schema and isinstance(value, bool)):
        return value
    if isinstance(value, models.Node):
        raise errors.RefError(f"{ref} is a {type(value).__name__}, not a {type_.__name__}")
    try:
        # Below a key that no model declares, such as `definitions`
        return type_.model_validate(value)
    except pydantic.ValidationError:
        raise errors.RefError(f"{ref} is not a {type_.__name__}") from None
