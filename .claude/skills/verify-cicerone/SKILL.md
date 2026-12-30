---
name: verify-cicerone
description: Prove that cicerone reads real OpenAPI documents correctly. Parses about 10,000 public OpenAPI 3 documents into nested Pydantic objects, and checks that nothing is lost, every field is typed and every $ref resolves. Use before you say that a change to cicerone/ works, when you check a bug report about a document, and before a release.
---

# Verify cicerone

A user gives cicerone a document that we never saw, and expects typed objects with everything in them. So the check uses the documents that real companies publish: all OpenAPI 3 files in [APIs.guru](https://github.com/APIs-guru/openapi-directory) and in [Jentic public APIs](https://github.com/jentic/jentic-public-apis).

## Run it

```sh
uv run pytest -q                                  # seconds: the OpenAPI field tables and examples
uv run python scripts/corpus.py --limit 300       # a fixed sample
uv run python scripts/corpus.py                   # every document
```

Run all three for a change to `cicerone/`. Run the last one after your last edit, not after each edit.

The first run downloads the documents to `/tmp/cicerone-corpus`, which takes much longer than the check. Run it in the background. Later runs use the same files, and take about 8 minutes on 4 cores. Each pull request that changes the code also checks every document, in `.github/workflows/documents.yml`. The commits of both collections are pinned, so a new failure comes from your change.

## What it proves

| Check | A failure means |
| --- | --- |
| `parse(source).to_dict() == source`, with types | cicerone lost or changed data |
| No key without a type, except `x-` keys | A field is missing from a model. One document with a wrong key is a mistake in that document. Three providers with the same key fail the check. |
| Each `$ref` gives an object of the correct type | A field has the wrong type, or `deref` is wrong |
| A copy with wrong values in random places still parses, and is still lossless | The repair of mistakes crashes or loses data |

The script reads YAML with cicerone's own loader, so it cannot see a mistake in the loader. `tests/test_yaml.py` covers that. It also does not cover documents in several files: see `tests/test_files.py`.

There are no OpenAPI 3.2 documents in the collections. `tests/conformance` covers 3.2 with the field tables and the examples of the OpenAPI text.

## When it fails

1. Read the document at the place that the message names. The file is in `/tmp/cicerone-corpus`.
2. Read what OpenAPI says about that object: `tests/fixtures/oai/`.
3. If the document is correct, cicerone is wrong. Add the smallest document that shows it to `tests/`, then fix the code.
4. If the document is wrong, add it to `scripts/corpus_exceptions.toml` with the mistake as the reason.

Do not add an exception for a document that OpenAPI permits. Do not write expected output with cicerone: the expected result is always the source.

## A document from a bug report

```sh
uv run python - api.yaml <<'EOF'
import sys

import cicerone

spec = cicerone.parse_file(sys.argv[1])
print(*spec.problems, sep="\n")
for endpoint in spec.operations():
    print(endpoint.method, endpoint.path, [parameter.name for parameter in endpoint.parameters])
EOF
```

## Clientele

Clientele generates Python from these objects, so it shows a wrong meaning that `to_dict()` can't. In a clone of `phalt/clientele`, install this checkout with `uv pip install -e ../cicerone`, then run `pytest tests/generators tests/e2e`.
