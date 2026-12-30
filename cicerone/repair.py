"""Validate data that can have mistakes. ``restore`` puts the wrong values back in the output."""

from __future__ import annotations

import copy
import typing

import pydantic

from cicerone import errors, models, pointers

AnyNode = typing.TypeVar("AnyNode", bound=models.Node)
# Names in an error location that are not in the data. See models.py.
_INTERNAL = frozenset({"\0entries", "\0schema", "\0boolean"})


class Removed(typing.NamedTuple):
    # The place in the source
    location: pointers.Location
    message: str
    value: typing.Any

    def problem(self) -> errors.Problem:
        return errors.Problem(pointers.join(self.location), self.message, self.value)


def _locate(data: typing.Any, reported: tuple[str | int, ...]) -> pointers.Location:
    """The place in the data that a Pydantic error is about.

    For a missing field, the location ends at the object that needs it.
    """
    location: list[str | int] = []
    for part in reported:
        if isinstance(part, str) and part in _INTERNAL:
            continue
        try:
            data = data[part]
        except (LookupError, TypeError):
            break
        location.append(part)
    return tuple(location)


def _in_order(location: pointers.Location) -> list[tuple[bool, str | int]]:
    return [(isinstance(part, str), part) for part in location]


def _take(data: typing.Any, location: pointers.Location, owned: set[int]) -> typing.Any:
    """Remove a value. Change only copies, and copy only the objects on the way to the value.

    Two places in the data can have the same object, because of a YAML alias. Each gets its own copy.
    """
    for part in location[:-1]:
        child = data[part]
        if id(child) not in owned:
            data[part] = child = copy.copy(child)
            owned.add(id(child))
        data = child
    return data.pop(location[-1])


def validate(model: type[AnyNode], source: typing.Any) -> tuple[AnyNode, typing.Any, list[Removed]]:
    """Validate. If something is wrong, take it out, remember it, and validate again.

    Returns the object, the data that is valid, and what is not in that data. ``source`` does not change.
    """
    data = source
    removed: list[Removed] = []
    owned: set[int] = set()
    while True:
        try:
            return model.model_validate(data), data, removed
        except pydantic.ValidationError as error:
            details = error.errors(include_url=False, include_context=False, include_input=False)
        wrong: dict[pointers.Location, str] = {}
        for detail in details:
            missing = f"`{detail['loc'][-1]}` is missing" if detail["type"] == "missing" else detail["msg"]
            wrong.setdefault(_locate(data, detail["loc"]), missing)
        if () in wrong:
            problems = [each.problem() for each in removed]
            raise errors.ParseError(
                f"This is not a usable {model.__name__} object", [*problems, errors.Problem("#", wrong[()], None)]
            )
        if data is source:
            data = copy.copy(source)
        outer = [where for where in wrong if not any(where[:end] in wrong for end in range(1, len(where)))]
        gaps = pointers.gaps(each.location for each in removed)
        # The last item of a list first, so that the others keep their index
        for where in sorted(outer, key=_in_order, reverse=True):
            value = _take(data, where, owned)
            removed.append(Removed(pointers.in_source(where, gaps), wrong[where], value))


def restore(data: typing.Any, removed: list[Removed]) -> None:
    """Put the removed values back, each in its place in the source."""
    for location, _, value in sorted(removed, key=lambda each: _in_order(each.location)):
        parent = data
        for part in location[:-1]:
            parent = parent[part]
        if isinstance(parent, list):
            parent.insert(typing.cast("int", location[-1]), value)
        else:
            # files.py can have put a new object in the place of an unusable `components`
            parent.setdefault(location[-1], value)
