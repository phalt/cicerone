from __future__ import annotations

import math
import typing

import pytest

from cicerone import yaml


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        # YAML 1.1 reads these as booleans, a date, base-60 numbers and an octal number
        ("no", "no"),
        ("on", "on"),
        ("2020-01-01", "2020-01-01"),
        ("12:30:45", "12:30:45"),
        ("1_000", "1_000"),
        ("=", "="),
        ("010", 10),
        # And these are the types of JSON
        ("true", True),
        ("False", False),
        ("null", None),
        ("~", None),
        ("-12", -12),
        ("0o17", 15),
        ("0xff", 255),
        ("1.5", 1.5),
        ("1e3", 1000.0),
        ("-.inf", -math.inf),
        ("'true'", "true"),
    ],
)
def test_scalars(text: str, expected: typing.Any) -> None:
    found = yaml.load(f"a: {text}")["a"]
    assert (found, type(found)) == (expected, type(expected))


def test_nan_and_empty() -> None:
    assert math.isnan(yaml.load("a: .nan")["a"])
    assert yaml.load("a:") == {"a": None}
    assert yaml.load("") is None


def test_keys_are_strings() -> None:
    assert yaml.load("{200: a, no: b, 1.0: c, null: d, true: e}") == {
        "200": "a",
        "no": "b",
        "1.0": "c",
        "null": "d",
        "true": "e",
    }


def test_a_key_that_is_not_a_string_is_an_error() -> None:
    with pytest.raises(yaml.YAMLError, match="a key must be a string"):
        yaml.load("? [a, b]\n: c")


def test_anchors_and_merges() -> None:
    assert yaml.load("a: &x {b: 1, c: 2}\nd: {<<: *x, c: 3}")["d"] == {"b": 1, "c": 3}


def test_only_the_api_version_is_text() -> None:
    document = yaml.load("openapi: 3.1\ninfo: {version: 1.10}\npaths: {version: 1.10}")
    assert document == {"openapi": "3.1", "info": {"version": "1.10"}, "paths": {"version": 1.1}}


def test_a_tab_that_the_c_parser_refuses() -> None:
    # From the documents of adyen.com in APIs.guru
    assert yaml.load("a:\n  b: |-\n    \t\n    text\n") == {"a": {"b": "\t\ntext"}}
