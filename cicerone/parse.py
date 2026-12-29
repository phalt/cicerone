"""Give a document, get an ``OpenAPI`` object."""

from __future__ import annotations

import json
import os  # noqa: TC003
import pathlib
import re
import typing
from urllib import request

from cicerone import document, errors, files, repair

_SUPPORTED = re.compile(r"3\.[012](\.|$)")


def parse_file(path: str | os.PathLike[str], *, strict: bool = False) -> document.OpenAPI:
    """Parse a JSON or YAML file.

    A ``$ref`` to another file in the same folder, or below it, is followed: its target becomes a component.
    """
    path = pathlib.Path(path)
    text = _decode(path.read_bytes())
    data = _load(text)
    if files.HAS_FILE_REF.search(text):
        _check_version(data)
        data = files.combine(data, path, _load)
    return _parse(data, strict)


def parse_url(url: str, *, strict: bool = False, timeout: float = 10) -> document.OpenAPI:
    """Download a JSON or YAML document and parse it. References to other documents are not followed."""
    if not url.lower().startswith(("http://", "https://")):
        raise ValueError(f"Not an http or https URL: {url}")
    with request.urlopen(url, timeout=timeout) as response:
        return parse_text(_decode(response.read()), strict=strict)


def parse_text(text: str, *, strict: bool = False) -> document.OpenAPI:
    """Parse a JSON or YAML string."""
    return _parse(_load(text), strict)


def parse_dict(data: dict[str, typing.Any], *, strict: bool = False) -> document.OpenAPI:
    """Parse a document that is already loaded. It is not changed."""
    return _parse(data, strict)


def _decode(content: bytes) -> str:
    try:
        return content.decode("utf-8-sig")
    except UnicodeDecodeError as error:
        raise errors.ParseError(f"Not UTF-8: {error}") from error


def _load(text: str) -> typing.Any:
    is_json = text.lstrip().startswith("{")
    if is_json:
        try:
            return json.loads(text)
        except (ValueError, RecursionError) as error:
            # YAML can start with "{" too
            json_error = error
    try:
        from cicerone import yaml
    except ModuleNotFoundError:
        if is_json:
            raise errors.ParseError(f"Not JSON: {json_error}") from None
        raise
    try:
        return yaml.load(text)
    except yaml.YAMLError as error:
        raise errors.ParseError(f"Not JSON: {json_error}" if is_json else f"Not YAML: {error}") from error


def _check_version(data: typing.Any) -> None:
    if not isinstance(data, dict):
        raise errors.ParseError(f"An OpenAPI document is an object, not {type(data).__name__}")
    if "openapi" not in data:
        name = f"Swagger {data['swagger']}" if "swagger" in data else "a document with no `openapi` field"
        raise errors.UnsupportedVersionError(f"cicerone reads OpenAPI 3.0, 3.1 and 3.2, and this is {name}")
    if not (isinstance(data["openapi"], str) and _SUPPORTED.match(data["openapi"])):
        raise errors.UnsupportedVersionError(
            f"cicerone reads OpenAPI 3.0, 3.1 and 3.2, and `openapi` is {data['openapi']!r}"
        )


def _parse(source: typing.Any, strict: bool) -> document.OpenAPI:
    _check_version(source)
    try:
        spec, _, removed = repair.validate(document.OpenAPI, source)
    except RecursionError as error:
        raise errors.ParseError("The document has too many levels, or contains itself") from error
    spec._removed.extend(removed)
    if strict and spec.problems:
        raise errors.ParseError(f"The document has {len(spec.problems)} problems", spec.problems)
    return spec
