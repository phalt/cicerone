"""Read YAML by the YAML 1.2 rules that OpenAPI asks for.

PyYAML follows YAML 1.1, where ``no`` is False, ``2020-01-01`` is a date and
``12:30`` is a number. OpenAPI permits only the types that JSON has, and only
strings as keys.
"""

from __future__ import annotations

import re
import typing

try:
    import yaml
except ModuleNotFoundError as error:
    raise ModuleNotFoundError('Reading YAML needs PyYAML: pip install "cicerone[yaml]"', name="yaml") from error

_TAG = "tag:yaml.org,2002:"
_NUMBER_START = list("-+.0123456789")


class _PythonLoader(yaml.SafeLoader):
    yaml_implicit_resolvers: typing.ClassVar[dict] = {}


for _name, _pattern, _first in (
    ("null", r"~|null|Null|NULL|", ["~", "n", "N", ""]),
    ("bool", r"true|True|TRUE|false|False|FALSE", list("tTfF")),
    ("int", r"[-+]?[0-9]+|0o[0-7]+|0x[0-9a-fA-F]+", _NUMBER_START),
    (
        "float",
        r"[-+]?(\.[0-9]+|[0-9]+(\.[0-9]*)?)([eE][-+]?[0-9]+)?|[-+]?\.(inf|Inf|INF)|\.(nan|NaN|NAN)",
        _NUMBER_START,
    ),
    ("merge", r"<<", ["<"]),
):
    _PythonLoader.add_implicit_resolver(_TAG + _name, re.compile(rf"(?:{_pattern})\Z"), _first)


def _integer(loader: yaml.SafeLoader, node: yaml.ScalarNode) -> int:
    return int(node.value, {"0o": 8, "0x": 16}.get(node.value[:2], 10))


def _float(loader: yaml.SafeLoader, node: yaml.ScalarNode) -> float:
    return float(node.value.lower().replace(".inf", "inf").replace(".nan", "nan"))


def _mapping(loader: yaml.SafeLoader, node: yaml.MappingNode) -> typing.Iterator[dict[str, typing.Any]]:
    # A generator, as in PyYAML, so that an anchor can refer to its own mapping
    mapping: dict[str, typing.Any] = {}
    yield mapping
    loader.flatten_mapping(node)
    for key, value in node.value:
        if not isinstance(key, yaml.ScalarNode):
            raise yaml.constructor.ConstructorError(None, None, "a key must be a string", key.start_mark)
        mapping[key.value] = loader.construct_object(value)


# JSON has no type for these tags
_PythonLoader.yaml_constructors = {
    tag: constructor
    for tag, constructor in yaml.SafeLoader.yaml_constructors.items()
    if tag is None or tag.removeprefix(_TAG) not in ("timestamp", "binary", "set", "omap", "pairs")
}
_PythonLoader.add_constructor(_TAG + "int", _integer)
_PythonLoader.add_constructor(_TAG + "float", _float)
_PythonLoader.add_constructor(_TAG + "map", _mapping)


class _FastLoader(getattr(yaml, "CSafeLoader", yaml.SafeLoader)):
    yaml_implicit_resolvers = _PythonLoader.yaml_implicit_resolvers
    yaml_constructors = _PythonLoader.yaml_constructors


def _child(node: yaml.Node | None, name: str) -> yaml.Node | None:
    if not isinstance(node, yaml.MappingNode):
        return None
    return next((value for key, value in node.value if key.value == name), None)


def _load(text: str, loader_class: type) -> typing.Any:
    loader = loader_class(text)
    try:
        root = loader.get_single_node()
        for version in (_child(root, "openapi"), _child(_child(root, "info"), "version")):
            # `version: 1.10` is the text "1.10", not the number 1.1
            if isinstance(version, yaml.ScalarNode) and version.tag in (_TAG + "int", _TAG + "float"):
                version.tag = _TAG + "str"
        return loader.construct_document(root) if root else None
    finally:
        loader.dispose()


def load(text: str) -> typing.Any:
    """The data in a YAML document. Raises ``yaml.YAMLError``."""
    try:
        try:
            return _load(text, _FastLoader)
        except yaml.YAMLError:
            # PyYAML's C parser refuses some tabs that its Python parser accepts
            return _load(text, _PythonLoader)
    except (ValueError, LookupError, TypeError, AttributeError) as error:
        # A tag with a wrong value, such as `!!int abc`
        raise yaml.YAMLError(f"a value does not fit its tag: {error}") from error
    except RecursionError as error:
        raise yaml.YAMLError("it has too many levels") from error


YAMLError = yaml.YAMLError
