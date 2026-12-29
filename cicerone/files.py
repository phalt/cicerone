"""Combine a document that uses several files into one document."""

from __future__ import annotations

import contextlib
import copy
import pathlib  # noqa: TC003
import re
import typing
from urllib import parse

from cicerone import document, errors, models, pointers, repair

# A quick look at the text, because almost no document needs this module
HAS_FILE_REF = re.compile(r"""\$ref["']?\s*:\s*(?:[|>][-+]?\s*)?["']?[^\s"'#]""")

_SECTIONS: dict[type[models.Node], str] = {
    models.Schema: "schemas",
    models.Response: "responses",
    models.Parameter: "parameters",
    models.Example: "examples",
    models.RequestBody: "requestBodies",
    models.Header: "headers",
    models.SecurityScheme: "securitySchemes",
    models.Link: "links",
    models.Callback: "callbacks",
    models.PathItem: "pathItems",
    models.MediaType: "mediaTypes",
}


class _Combiner:
    def __init__(self, root: dict[str, typing.Any], path: pathlib.Path, load: typing.Callable[[str], typing.Any]):
        self.root = root
        self.path = path.resolve()
        self.load = load
        self.loaded: dict[pathlib.Path, typing.Any] = {}
        # The new reference for each target that is already in the document
        self.moved: dict[tuple[pathlib.Path, str, str], str] = {}

    def fix(self, node: models.Node, data: typing.Any, path: pathlib.Path) -> None:
        """Change the references in ``data``. ``node`` is the same part of the document, from the file ``path``."""
        for location, child in pointers.walk(node):
            ref = getattr(child, "ref", None)
            if ref is None and not isinstance(child, models.Discriminator):
                continue
            target = data
            for part in location:
                target = target[part]
            if ref is not None:
                target["$ref"] = self.move(ref, type(child), path)
            elif isinstance(child, models.Discriminator):
                for name, mapped in child.mapping.items():
                    # A value can also be the name of a component
                    if "#" in mapped or "/" in mapped or "." in mapped:
                        target["mapping"][name] = self.move(mapped, models.Schema, path)

    def move(self, ref: str, type_: type[models.Node], path: pathlib.Path) -> str:
        """Put the target of a reference in the document. Returns the reference to it."""
        name, _, fragment = ref.partition("#")
        parts = parse.urlsplit(name)
        if parts.scheme or parts.netloc:
            return ref
        file = (path.parent / parse.unquote(name)).resolve() if name else path
        if file == self.path:
            return f"#{fragment}"
        # resolve() follows symbolic links, so a link cannot leave the folder
        if not file.is_relative_to(self.path.parent) or not file.is_file():
            return ref
        section = _SECTIONS[type_]
        key = (file, fragment, section)
        if key in self.moved:
            return self.moved[key]
        try:
            if file not in self.loaded:
                self.loaded[file] = self.load(file.read_text(encoding="utf-8-sig"))
            value = self.loaded[file]
            for part in pointers.split(fragment) if fragment else []:
                value = value[int(part)] if isinstance(value, list) else value[part]
        except (LookupError, TypeError, ValueError, OSError, errors.ParseError):
            return ref

        components = self.root.setdefault("components", {})
        if not isinstance(components, dict) or not isinstance(components.setdefault(section, {}), dict):
            return ref
        wanted = pointers.split(fragment)[-1] if fragment.strip("/") else file.name.split(".")[0]
        # Component names can have only these characters
        wanted = re.sub(r"[^A-Za-z0-9._-]", "_", wanted)
        unique, number = wanted, 2
        while unique in components[section]:
            unique, number = f"{wanted}_{number}", number + 1
        # Before fix(), because the target can refer to itself
        self.moved[key] = f"#/components/{section}/{unique}"
        components[section][unique] = value = copy.deepcopy(value)
        # The parser reports a target that is not usable
        with contextlib.suppress(errors.ParseError):
            node, data, removed = repair.validate(type_, value)
            self.fix(node, data, file)
            repair.restore(data, removed)
            components[section][unique] = data
        return self.moved[key]


def combine(
    root: dict[str, typing.Any], path: pathlib.Path, load: typing.Callable[[str], typing.Any]
) -> dict[str, typing.Any]:
    """A copy of ``root`` where the targets in other files are components.

    A reference stays as it is when its file is missing, or is outside the folder of ``path``.
    """
    spec, data, removed = repair.validate(document.OpenAPI, copy.deepcopy(root))
    combiner = _Combiner(data, path, load)
    combiner.fix(spec, data, combiner.path)
    repair.restore(data, removed)
    return data
