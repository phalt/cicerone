"""Validate data that can have mistakes, and lose nothing."""

from __future__ import annotations

import copy
import typing

import pydantic

from cicerone import errors, models, pointers

AnyNode = typing.TypeVar("AnyNode", bound=models.Node)


class Removed(typing.NamedTuple):
    location: pointers.Location
    message: str
    value: typing.Any

    def problem(self) -> errors.Problem:
        return errors.Problem(pointers.join(self.location), self.message, self.value)


def _locate(data: typing.Any, reported: tuple[str | int, ...]) -> pointers.Location:
    """The place in the data that a Pydantic error is about.

    Pydantic's location also has names of its own, which start with NUL (see models.py). For a
    missing field, the location ends at the object that needs it.
    """
    location: list[str | int] = []
    for part in reported:
        if isinstance(part, str) and part.startswith("\0"):
            continue
        try:
            data = data[part]
        except (LookupError, TypeError):
            break
        location.append(part)
    return tuple(location)


def _parent(data: typing.Any, location: pointers.Location) -> typing.Any:
    for part in location[:-1]:
        data = data[part]
    return data


def validate(model: type[AnyNode], source: typing.Any) -> tuple[AnyNode, typing.Any, list[Removed]]:
    """Validate. If something is wrong, take it out, remember it, and validate again.

    Returns the object, the data that is valid, and what is not in that data. ``source`` does not change.
    """
    data = source
    removed: list[Removed] = []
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
            data = copy.deepcopy(source)
        outer = [where for where in wrong if not any(where[:end] in wrong for end in range(1, len(where)))]
        # The last item of a list first, so that the others keep their index
        for where in sorted(outer, key=lambda each: [(isinstance(part, str), part) for part in each], reverse=True):
            removed.append(Removed(where, wrong[where], _parent(data, where).pop(where[-1])))


def restore(data: typing.Any, removed: list[Removed]) -> None:
    """Put the removed values back."""
    for location, _, value in reversed(removed):
        parent = _parent(data, location)
        if isinstance(parent, list):
            parent.insert(typing.cast("int", location[-1]), value)
        else:
            parent[location[-1]] = value
