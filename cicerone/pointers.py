"""JSON pointers (RFC 6901), as URI fragments."""

from __future__ import annotations

import functools
import itertools
import re
import typing
from urllib import parse

import pydantic

from cicerone import errors, models

Location = tuple[str | int, ...]
# For each list, the items that are in the source and not in the objects
Gaps = dict[Location, set[int]]
_ENTRIES = "\0entries"
_INDEX = re.compile(r"0|[1-9][0-9]*")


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


@functools.cache
def _typed_fields(model: type[models.Node]) -> list[tuple[str, str]]:
    """The fields that can have objects of cicerone. The others have free data, such as an example."""
    return [
        (field.alias or name, name)
        for name, field in model.model_fields.items()
        if "typing.Any" not in str(field.annotation)
    ]


def gaps(removed: typing.Iterable[Location]) -> Gaps:
    """The list items that the parser removed. Without them, the items after them have the wrong index."""
    found: Gaps = {}
    for *parent, last in removed:
        if isinstance(last, int):
            found.setdefault(tuple(parent), set()).add(last)
    return found


def _source_indexes(location: Location, gaps: Gaps) -> typing.Iterator[int]:
    missing = gaps.get(location)
    return (index for index in itertools.count() if index not in missing) if missing else itertools.count()


def in_source(location: Location, gaps: Gaps) -> Location:
    """The place in the source of a place in the data without the removed items."""
    result: Location = ()
    for part in location:
        if isinstance(part, int):
            part = next(itertools.islice(_source_indexes(result, gaps), part, None))
        result = (*result, part)
    return result


def ref_of(node: typing.Any) -> str | None:
    """The ``$ref`` of an object. An object that cannot have one can still have a key with the name ``ref``."""
    return node.ref if isinstance(node, models.Referenceable) else None


def walk(
    value: typing.Any, gaps: Gaps | None = None, location: Location = ()
) -> typing.Iterator[tuple[Location, models.Node]]:
    """Each typed object in a value. Free data, such as an example, has none."""
    gaps = gaps or {}
    if isinstance(value, models.Node):
        yield location, value
        for alias, name in _typed_fields(type(value)):
            child = getattr(value, name)
            if child and isinstance(child, models.Node | dict | list):
                yield from walk(child, gaps, location if alias == _ENTRIES else (*location, alias))
        return
    pairs = value.items() if isinstance(value, dict) else zip(_source_indexes(location, gaps), value, strict=False)
    for key, child in pairs:
        if isinstance(child, models.Node | dict | list):
            yield from walk(child, gaps, (*location, key))


def item(value: list, part: str) -> typing.Any:
    """The item that a part of a pointer means."""
    if not _INDEX.fullmatch(part):
        raise KeyError(part)
    return value[int(part)]


def _step(value: typing.Any, part: str, missing: typing.Collection[int]) -> typing.Any:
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
    if isinstance(value, list):
        if missing and _INDEX.fullmatch(part):
            if int(part) in missing:
                raise KeyError(part)
            part = str(int(part) - sum(index < int(part) for index in missing))
        return item(value, part)
    raise KeyError(part)


def find(root: models.Node, ref: str, type_: type[models.Node], gaps: Gaps) -> typing.Any:
    """The object of type ``type_`` at a pointer. It follows no references."""
    if not ref.startswith("#/"):
        what = "an anchor" if ref.startswith("#") else "another document"
        raise errors.RefError(f"{ref} points to {what}, which cicerone does not load")
    value: typing.Any = root
    location: Location = ()
    try:
        for part in split(ref):
            missing = gaps.get(location, ()) if gaps else ()
            is_list = isinstance(value, list)
            value = _step(value, part, missing)
            location = (*location, int(part) if is_list else part)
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
