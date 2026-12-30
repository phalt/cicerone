"""Check cicerone against thousands of public OpenAPI documents.

    uv run python scripts/corpus.py                 # everything, a few minutes
    uv run python scripts/corpus.py --limit 300     # a fixed sample, for a first check
    uv run python scripts/corpus.py --download      # only download, for the cache in CI

The expected result never comes from cicerone. It is the source document.

1. Lossless: ``parse(source).to_dict() == source``.
2. Typed: a key that no model declares, and that is not an ``x-`` extension, is a
   mistake in the document. If three providers have the same one, it must be in
   corpus_exceptions.toml with a reason, because it could be a mistake in cicerone.
3. References: each ``$ref`` resolves. The exceptions are a target that is not in
   the source document, and the documents in corpus_exceptions.toml.
4. Damage: put wrong values in random places. The document must still parse and
   still be lossless.
"""

from __future__ import annotations

import argparse
import collections
import copy
import dataclasses
import json
import math
import multiprocessing
import pathlib
import random
import subprocess
import sys
import tomllib
import typing
import urllib.parse

import cicerone
from cicerone import yaml as cicerone_yaml

HERE = pathlib.Path(__file__).resolve().parent
EXCEPTIONS = HERE / "corpus_exceptions.toml"
# (repository, commit, pathspec). Commits are pinned so that a failure is always a change in cicerone.
SOURCES = {
    "apis-guru": (
        "https://github.com/APIs-guru/openapi-directory",
        "f04b8d0bcd39c52e1cf3ad7a5fe744709832ae49",
        "APIs/*/openapi.yaml",
    ),
    "jentic": (
        "https://github.com/jentic/jentic-public-apis",
        "156323b92ca465736d763f93c9f8b765c42c54c3",
        "apis/openapi/*/openapi.json",
    ),
}
WRONG_VALUES: tuple[typing.Any, ...] = (None, 5, 1.5, True, "oops", [1], {"a": 1})


@dataclasses.dataclass
class Result:
    name: str
    unreadable: str = ""
    failures: list[str] = dataclasses.field(default_factory=list)
    problems: int = 0
    objects: int = 0
    refs: int = 0
    untyped: collections.Counter[str] = dataclasses.field(default_factory=collections.Counter)
    broken_refs: list[str] = dataclasses.field(default_factory=list)
    dangling: int = 0
    damaged: int = 0
    damaged_root: int = 0


def same(left: typing.Any, right: typing.Any) -> bool:
    """Equality that also compares types, so that 1, 1.0 and True are all different."""
    if type(left) is not type(right):
        return False
    if isinstance(left, dict) and isinstance(right, dict):
        return left.keys() == right.keys() and all(same(value, right[key]) for key, value in left.items())
    if isinstance(left, list) and isinstance(right, list):
        return len(left) == len(right) and all(map(same, left, right))
    if isinstance(left, float) and isinstance(right, float) and math.isnan(left):
        return math.isnan(right)
    return left == right


def in_source(source: typing.Any, ref: str) -> bool:
    """True if a reference has a target. This does not use cicerone, because it checks cicerone."""
    if not ref.startswith("#/"):
        return False
    for part in urllib.parse.unquote(ref[2:]).split("/"):
        key = part.replace("~1", "/").replace("~0", "~")
        try:
            source = source[int(key) if isinstance(source, list) else key]
        except (LookupError, TypeError, ValueError):
            return False
    return True


def damage(source: typing.Any, chance: random.Random, count: int = 5) -> typing.Any:
    """A copy of a document with wrong values in random places."""
    damaged = copy.deepcopy(source)
    places: list[tuple[typing.Any, typing.Any]] = []
    todo = [damaged]
    while todo:
        node = todo.pop()
        for key, value in node.items() if isinstance(node, dict) else enumerate(node):
            places.append((node, key))
            if isinstance(value, dict | list):
                todo.append(value)
    for node, key in chance.sample(places, min(count, len(places))):
        node[key] = copy.deepcopy(chance.choice(WRONG_VALUES))
    return damaged


def check(job: tuple[str, str, int]) -> Result:
    name, path, copies = job
    result = Result(name)
    text = pathlib.Path(path).read_text(encoding="utf-8")
    try:
        source = json.loads(text) if path.endswith(".json") else cicerone_yaml.load(text)
    except Exception as error:
        result.unreadable = f"{type(error).__name__}: {error}".splitlines()[0]
        return result
    if not isinstance(source, dict) or not str(source.get("openapi", "")).startswith("3."):
        result.unreadable = "not an OpenAPI 3 document"
        return result
    untouched = copy.deepcopy(source)
    try:
        spec = cicerone.parse_dict(source)
        if not same(source, untouched):
            result.failures.append("parsing changed the source")
        if not same(spec.to_dict(), source):
            result.failures.append("not lossless")
        for pointer, node in spec.walk():
            result.objects += 1
            result.untyped.update(
                f"{type(node).__name__}.{key}" for key in node.model_extra or {} if not key.startswith("x-")
            )
            if ref := getattr(node, "ref", None):
                result.refs += 1
                try:
                    spec.deref(node)
                except cicerone.RefError as error:
                    if in_source(source, ref):
                        result.broken_refs.append(f"{ref} at {pointer}: {error}")
                    else:
                        result.dangling += 1
        result.problems = len(spec.problems)
    except cicerone.ParseError as error:
        result.unreadable = " ".join(str(error).split())
        return result
    except Exception as error:
        result.failures.append(f"{type(error).__name__}: {error}"[:300])
        return result

    chance = random.Random(name)
    for _ in range(copies):
        damaged = damage(source, chance)
        result.damaged += 1
        try:
            if not same(cicerone.parse_dict(damaged).to_dict(), damaged):
                result.failures.append("damaged copy is not lossless")
        except (cicerone.ParseError, cicerone.UnsupportedVersionError):
            # Only a broken root may stop the parse. `info` and `openapi` are the only required root fields.
            root = [source.get("openapi"), source.get("info")], [damaged.get("openapi"), damaged.get("info")]
            if same(*root):
                result.failures.append("damage below the root stopped the parse")
            result.damaged_root += 1
        except Exception as error:
            result.failures.append(f"damaged copy: {type(error).__name__}: {error}"[:300])
    return result


def git(*args: str, cwd: pathlib.Path, stdin: str = "") -> str:
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True, input=stdin).stdout


def fetch(cache: pathlib.Path, limit: int | None) -> list[tuple[str, pathlib.Path]]:
    """Download the documents at the pinned commits. A sample downloads only its own files."""
    found = []
    for source, (url, commit, pathspec) in SOURCES.items():
        repository = cache / source
        if not (repository / ".git").exists():
            repository.mkdir(parents=True)
            git("init", "-q", cwd=repository)
            git("remote", "add", "origin", url, cwd=repository)
        git("config", "core.quotePath", "false", cwd=repository)
        # The commit is in this file after a fetch. A cached copy needs no network.
        fetched = repository / ".git" / "FETCH_HEAD"
        if not fetched.exists() or commit not in fetched.read_text(encoding="utf-8"):
            git("fetch", "-q", "--depth", "1", "--filter=blob:none", "origin", commit, cwd=repository)
        # Each entry is "mode type hash<tab>name"
        entries = [entry.partition("\t") for entry in git("ls-tree", "-r", "-z", commit, cwd=repository).split("\0")]
        hashes = {name: entry.split()[-1] for entry, _, name in entries if name}
        prefix, _, filename = pathspec.partition("*")
        names = sorted(
            name
            for name in hashes
            # Jentic also has a copy of APIs.guru
            if name.startswith(prefix) and name.endswith(filename) and "apis.guru" not in name
        )
        if limit is not None:
            names = sorted(random.Random(0).sample(names, min(limit // len(SOURCES), len(names))))
        missing = [name for name in names if not (repository / name).exists()]
        # git marks an object that it does not have with "?"
        objects = git("rev-list", "--objects", "--missing=print", commit, cwd=repository).split() if missing else []
        blobs = "\n".join({hashes[name] for name in missing} & {each[1:] for each in objects if each[0] == "?"})
        if blobs:
            # Without this, checkout sends one request for each file
            options = "-q", "--no-tags", "--no-write-fetch-head", "--filter=blob:none", "--stdin"
            git("-c", "fetch.negotiationAlgorithm=noop", "fetch", *options, "origin", cwd=repository, stdin=blobs)
        for start in range(0, len(missing), 500):
            git(
                "checkout",
                "-q",
                commit,
                "--",
                *(f":(literal){name}" for name in missing[start : start + 500]),
                cwd=repository,
            )
        found += [(f"{source}/{name}", repository / name) for name in names]
    return found


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--limit", type=int, help="check a fixed sample of this many documents")
    parser.add_argument("--cache", type=pathlib.Path, default=pathlib.Path("/tmp/cicerone-corpus"))
    parser.add_argument("--damaged", type=int, default=2, help="damaged copies of each document")
    parser.add_argument("--download", action="store_true", help="download the documents and stop")
    parser.add_argument("--show", type=int, default=20, help="how many failures to print")
    args = parser.parse_args()

    exceptions = tomllib.loads(EXCEPTIONS.read_text(encoding="utf-8"))
    files = fetch(args.cache, args.limit)
    if args.download:
        print(f"{len(files)} documents in {args.cache}")
        return 0
    # Damaged copies of the largest documents take minutes and find nothing new
    jobs = [(name, str(path), args.damaged if path.stat().st_size < 300_000 else 0) for name, path in files]
    jobs.sort(key=lambda job: -pathlib.Path(job[1]).stat().st_size)
    with multiprocessing.Pool() as pool:
        results = list(pool.imap_unordered(check, jobs, chunksize=4))

    failures = []
    for result in results:
        if result.unreadable and result.name not in exceptions["unreadable"]:
            failures.append(f"{result.name}: unreadable: {result.unreadable}")
        failures += [f"{result.name}: {failure}" for failure in result.failures]
        if result.broken_refs and result.name not in exceptions["broken_refs"]:
            failures.append(f"{result.name}: {len(result.broken_refs)} broken refs, first {result.broken_refs[0]}")

    providers: dict[str, set[str]] = collections.defaultdict(set)
    for result in results:
        for key in result.untyped:
            providers[key].add(
                result.name.removeprefix("jentic/apis/openapi/").removeprefix("apis-guru/APIs/").split("/")[0]
            )
    failures += [
        f"untyped {key} in {len(names)} providers, such as {min(names)}"
        for key, names in providers.items()
        if len(names) >= 3 and key not in exceptions["untyped"]
    ]

    readable = [result for result in results if not result.unreadable]
    passed = sum(not result.failures for result in readable)
    share = 100 * passed / len(readable)
    print(f"{len(results)} documents, {len(results) - len(readable)} unreadable")
    print(f"{passed} of {len(readable)} parsed and gave back their source ({share:.2f}%)")
    print(f"{sum(bool(r.problems) for r in readable)} documents have problems")
    print(f"{sum(r.objects for r in readable)} objects, {sum(sum(r.untyped.values()) for r in readable)} untyped keys")
    print(
        f"{sum(r.refs for r in readable)} references, "
        f"{sum(r.dangling for r in readable)} without a target in the source, "
        f"{sum(len(r.broken_refs) for r in readable)} to an object of another type"
    )
    print(
        f"{sum(r.damaged for r in readable)} damaged copies, "
        f"{sum(r.damaged_root for r in readable)} refused because of a broken root"
    )
    print(f"{len(failures)} failures")
    for failure in sorted(failures)[: args.show]:
        print(f"  {failure}")
    return bool(failures)


if __name__ == "__main__":
    sys.exit(main())
