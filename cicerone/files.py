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
        # The names of the components that are only a reference to another file
        self.names: dict[tuple[pathlib.Path, str, str], str] = {}
        self.placed: set[pointers.Location] = set()

    def fix(self, node: models.Node, data: typing.Any, path: pathlib.Path) -> None:
        """Change the references in ``data``. ``node`` is the same part of the document, from the file ``path``."""
        for location, child in pointers.walk(node):
            ref = pointers.ref_of(child)
            if ref is None and not isinstance(child, models.Discriminator):
                continue
            if path == self.path and location in self.placed:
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

    def place(self, components: models.Components) -> None:
        """Replace ``User: {$ref: User.yaml}`` with the target, so that the component keeps its name."""
        whole = [
            (location, child, ref)
            for location, child in pointers.walk(components)
            if len(location) == 2 and (ref := pointers.ref_of(child)) is not None and len(child.model_fields_set) == 1
        ]
        # First all names, because a target can refer to the next component
        for location, child, ref in whole:
            if (file := self.find(ref, self.path)) and file != self.path:
                key = (file, ref.partition("#")[2], _SECTIONS[type(child)])
                self.names.setdefault(key, str(location[1]))
        for _, child, ref in whole:
            self.move(ref, type(child), self.path)

    def find(self, ref: str, path: pathlib.Path) -> pathlib.Path | None:
        """The file that a reference in the file ``path`` points to. None if cicerone does not load it."""
        name, _, fragment = ref.partition("#")
        try:
            parts = parse.urlsplit(name)
            file = (path.parent / parse.unquote(name)).resolve() if name else path
            # `#User` is an anchor, not a pointer
            if parts.scheme or parts.netloc or not (fragment == "" or fragment.startswith("/")):
                return None
            # resolve() follows symbolic links, so a link cannot leave the folder
            return file if file.is_relative_to(self.path.parent) and file.is_file() else None
        except (OSError, ValueError):
            return None

    def move(self, ref: str, type_: type[models.Node], path: pathlib.Path) -> str:
        """Put the target of a reference in the document. Returns the reference to it."""
        file = self.find(ref, path)
        if file is None:
            return ref
        fragment = ref.partition("#")[2]
        if file == self.path:
            return f"#{fragment}"
        section = _SECTIONS[type_]
        key = (file, fragment, section)
        if key in self.moved:
            return self.moved[key]
        try:
            if file not in self.loaded:
                self.loaded[file] = self.load(file.read_text(encoding="utf-8-sig"))
            value = self.loaded[file]
            for part in pointers.split(fragment) if fragment else []:
                value = pointers.item(value, part) if isinstance(value, list) else value[part]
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
        if key in self.names:
            unique = self.names[key]
            self.placed.add(("components", section, unique))
        # Before fix(), because the target can refer to itself
        self.moved[key] = pointers.join(("components", section, unique))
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
    combiner.place(spec.components)
    combiner.fix(spec, data, combiner.path)
    repair.restore(data, removed)
    return data
