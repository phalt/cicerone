"""Every exception that cicerone raises on purpose."""

from __future__ import annotations

import typing


class Problem(typing.NamedTuple):
    """Something in a document that OpenAPI does not permit, or that cicerone cannot follow."""

    pointer: str
    message: str
    value: typing.Any

    def __str__(self) -> str:
        return f"{self.pointer}: {self.message}"


class CiceroneError(Exception):
    """The base of all cicerone errors."""


class ParseError(CiceroneError):
    """The text is not JSON or YAML, or the document is too broken to give a model."""

    def __init__(self, message: str, problems: typing.Sequence[Problem] = ()) -> None:
        super().__init__("\n".join([message, *(f"  {problem}" for problem in problems)]))
        self.problems = list(problems)


class UnsupportedVersionError(CiceroneError):
    """The document is not OpenAPI 3.0, 3.1 or 3.2."""


class RefError(CiceroneError):
    """A ``$ref`` that has no target, has a target of another type, or is a loop."""
