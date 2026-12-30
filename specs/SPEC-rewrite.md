# Spec: rewrite Cicerone from first principles

Status: built on 29 December 2026, after Paul started it with "autopilot". It becomes release 1.0. [Changes during the build](#changes-during-the-build) wins over the text before it.

Replaces `specs/SPEC-cicerone-next.md` and `tasks/`, which are in the git history. That work changed the old code in 37 steps, and 5 are done. This spec deletes the old code. It keeps the facts and the tests that the earlier work produced.

## Goal

Cicerone turns an OpenAPI 3 document into nested Pydantic objects. `to_dict()` gives back the original document.

```python
import cicerone

spec = cicerone.parse_file("openapi.yaml")
user = spec.components.schemas["User"]
user.properties["email"].format       # "email"
spec.to_dict()                        # equal to the source document
```

The work is complete when all of these are true:

1. Every field in OpenAPI 3.0, 3.1 and 3.2 is a typed attribute.
2. Every document that is valid YAML or JSON, and has a usable root, gives a model. `to_dict()` gives back the source, also when the source has mistakes.
3. Clientele generates from these models. `clientele/generators/cicerone_compat.py` and its tests are deleted.
4. Pydantic is the only required dependency. YAML is an extra: `pip install "cicerone[yaml]"`.

Not in this work: Swagger 2.0, OpenAPI 4, checking of request data, linting, and generation of Pydantic classes from schemas. The last one is the job of Clientele.

## Why a rewrite

The old design writes parsing code by hand for each object. Pydantic already does this work. The hand-written code is where data gets lost.

I tested this with a prototype before I wrote the spec. It covers the 30 OpenAPI objects, a YAML loader, and recovery from mistakes, in about 200 dense lines. Cicerone today has 2,800 lines.

The number of files that parse is almost the same. The difference is what you get after the parse.

| Check | `main` today | Prototype |
| --- | --- | --- |
| [APIs.guru](https://github.com/APIs-guru/openapi-directory) OpenAPI 3 files that give a model (1,970 files) | 1,955 | 1,967 |
| Files where the model gives back the exact source | No such function | 1,967 |
| Time to build models from loaded data | 42 s for 1,923 files | 26 s for 1,965 files |
| An operation's parameter replaces the path's parameter (194 cases in 9 of 2,202 files) | No. It gives both, and Clientele uses the wrong one. | Not built yet |
| Boolean schemas, such as `properties: {x: true}` | Dropped, with no message | Kept |
| Field rows in the OpenAPI tables (3.0.4, 3.1.2, 3.2.1) that have a typed attribute | Gaps listed in `allowlist.toml` | 464 of 464 |
| Complete documents in the text of the OpenAPI specification | Fails on an unquoted `version: 3.1` | 12 of 12 |

Notes on the numbers:

- The times are the sum of the work in 4 processes, from one run each. The runs did not have the same load, so read them as "not slower".
- The 3 other files are not valid YAML. Two have control characters, and one has a broken block.
- PyYAML's fast C loader refuses 32 files that contain a tab, and its Python loader accepts them. Cicerone uses the Python loader today. The new loader tries the fast one first.
- Two of the 1,967 have mistakes, and gave a model with recorded problems. The other 1,965 needed no recovery.
- The 464 rows include 10 that are not plain attributes. `$ref`, and `summary` and `description` next to it, are on each object that can be a reference. `Responses.default` is a key of the responses map.

## The source of truth

**The collection is smaller than we thought.** APIs.guru has 4,138 files, but 2,168 are Swagger 2.0. That leaves 1,970 OpenAPI 3 files: 1,863 are 3.0, 107 are 3.1, and none are 3.2.

**Add a second collection.** [Jentic public APIs](https://github.com/jentic/jentic-public-apis) has 8,160 `openapi.json` files that it does not take from APIs.guru, under the CC0 licence. In a random sample of 240 files, all were OpenAPI 3 and 46 were 3.1. The prototype gave a model for all 240, and 3 of them had mistakes. Some APIs are probably in both collections.

**There is no public collection for 3.2.** The evidence for 3.2 is the OpenAPI text: its field tables and its examples.

**The expected output is not a file that Cicerone writes.** If the new code writes the expected output, the test only shows that the code agrees with itself. These five sources do not depend on the code:

| # | Check | What it finds |
| --- | --- | --- |
| 1 | `parse(source).to_dict() == source`, for each file. Types must match too, so `1` is not `True`. | Lost or changed data |
| 2 | Each key that is not typed and does not start with `x-` must be on a reviewed list. | Data that is kept but not typed. Check 1 cannot see this. |
| 3 | The OpenAPI field tables, read from the vendored specification text | Missing fields, 3.2 included |
| 4 | Take a real document, put wrong values in random places, and parse it. It must give a model, and `to_dict()` must equal the damaged document. | Crashes and lost data in recovery |
| 5 | The Python code that Clientele generates, before and after | Wrong meaning |

What the prototype showed:

- Check 2 found 127 such keys in 4 million objects. They are mistakes in the files, or old JSON Schema words such as `definitions`.
- Check 4 ran on 1,260 damaged copies of 210 Jentic files. 1,216 gave a model, and all 1,216 gave back the exact source. The other 44 had a broken `info` or `openapi`, which is an error by design.
- Check 1 also found a mistake in the prototype. It did not know that a callback can be a `$ref`.

## Design

Four rules decide everything else.

1. **Models are declarations.** A model has the fields of one OpenAPI object, with the OpenAPI names as aliases. No model has its own `from_dict`.
2. **Read by keyword, not by version.** `itemSchema` is typed in a 3.1 document too, because FastAPI writes it there. The version matters in one place only: whether the keywords next to a schema `$ref` apply.
3. **An object holds only its own data.** A question that needs the whole document is a method on the document.
4. **Nothing is lost in silence.** A wrong value goes to `spec.problems`.

### Files

| File | Content |
| --- | --- |
| `models.py` | The objects, and the root `OpenAPI` |
| `parse.py` | `parse_file`, `parse_url`, `parse_text`, `parse_dict`, and recovery |
| `yaml.py` | The YAML 1.2 loader. The only file that imports PyYAML. |
| `refs.py` | Pointers, `resolve`, and files that refer to other files |
| `errors.py` | `CiceroneError`, `ParseError`, `UnsupportedVersionError`, `RefError` |

Budget: 1,000 lines in total. If a change needs more, explain why in the pull request.

### Models

- Unknown keys are allowed and kept. `x-` keys are in `node.extensions`.
- Validation is strict. `"true"` is not a boolean, because a silent conversion changes the document.
- Models are frozen.
- An absent list or map is empty, so you can loop over it. `security` is the exception: absent means "use the document's rules", and `[]` means "no security".
- A schema can be `True` or `False` in each place where OpenAPI permits it.
- Paths, responses and callbacks are maps with `x-` keys next to them. You use them as a dictionary: `spec.paths["/users"].get`.
- Properties that need no document: `schema.types` is always a list. `schema.has_const` and `schema.has_default` separate "absent" from `null`.

### Methods on the document

| Method | Answer |
| --- | --- |
| `spec.operations()` | Each operation, ready to use: path, method, and the parameters, security and servers that apply. It follows a `$ref` on the path item. An operation's parameter replaces the path's parameter with the same name and location. |
| `spec.deref(node)` | The object that a `$ref` points to. It follows chains. A loop is a `RefError`. |
| `spec.resolve(ref, type)` | The same, for a string |
| `spec.component_name(ref)` | `("schemas", "User")`, with `~1` and `%7B` decoded. `None` for a reference to something deeper. |
| `spec.is_nullable(schema)` | One answer for `nullable`, `type: [x, "null"]`, and a `null` member in `anyOf` or `oneOf` |
| `spec.walk()` | Each object, with its JSON pointer |
| `spec.problems` | The mistakes that recovery removed: pointer, message and value |
| `spec.to_dict()` | The document |

`deref` gets the type from the object that has the `$ref`, not from the text of the pointer. This makes deep pointers correct.

### YAML

OpenAPI permits only the JSON types in YAML. PyYAML follows the older YAML 1.1, and this causes several "malformed document" cases: `no:` becomes `False`, `200:` becomes a number, and `2020-01-01` becomes a date.

The new loader uses the YAML 1.2 rules, and keys are always strings. It reads `openapi` and `info.version` as text, so `1.10` does not become `1.1`. A YAML file without the extra installed gives an error that names the package to install.

### Mistakes in a document

1. Validate. If it is correct, there is no extra work.
2. If not, remove each wrong value, record it as a problem, and validate again.
3. `to_dict()` puts the values back.

`strict=True` raises one `ParseError` with all problems. A Swagger 2.0 document, or an `openapi` that is not 3.0, 3.1 or 3.2, raises `UnsupportedVersionError`. A broken root, such as an `info` with no title, raises `ParseError`.

### Several files

`parse_file` follows a relative `$ref` to another file in the same folder or below. It moves the target into `components`, so the result is always one document. For such a document, `to_dict()` gives the combined document.

A reference to a URL, or to a file outside the folder, is a problem and is not loaded.

This part has no evidence yet. No file that we parsed has such a reference, because these collections hold combined documents. It needs its own test files.

## What each compatibility case becomes

This is each case in `cicerone_compat.py`, and the related workarounds in `cli.py` and `shared/utils.py`. "Wrong today" means I ran the current code and saw the result, or read it in the code for row 2. Each row becomes a test in Cicerone.

| # | Case | Today | New Cicerone |
| --- | --- | --- | --- |
| 1 | `200:` in YAML is a number | `cli.py` converts all keys | The loader |
| 2 | `version: 1.0` is a number | `cli.py` converts it. `1.10` becomes `1.1`. | The loader |
| 3 | Swagger 2.0 is reported as 3.0.0 | `cli.py` checks for the `swagger` key | `UnsupportedVersionError` |
| 4 | JSON or YAML from a URL | `cli.py` looks at the name, then tries both | `parse_url` |
| 5 | `type: [string, "null"]` | Changed to `nullable: true` | `types`, `is_nullable` |
| 6 | `type: [string, integer]` | Changed to `anyOf`, with 4 keywords copied | `types` |
| 7 | `type: ["null"]` | **Wrong today.** Becomes a nullable string. | `types == ["null"]` |
| 8 | A 3.1 file: `contentMediaType` with no `contentEncoding` | Changed to `format: binary` | Both are typed. Clientele decides that it is `bytes`. |
| 9 | The 3.1 changes inside `prefixItems`, `not`, `patternProperties` and `$defs` | **Wrong today.** Not reached. | Typed at every depth |
| 10 | A key with the name `schema` in example data | **Wrong today.** The example is changed. | Examples are never touched |
| 11 | `$ref`, `enum`, `const`, `default`, `discriminator`, `deprecated` and `requestBody` | Taken from `__pydantic_extra__` | Typed |
| 12 | A `default` or `const` that is `0`, `false` or `null` | Checked with `in` | `has_default`, `has_const` |
| 13 | `additionalProperties: false` | **Wrong today.** Dropped. | `False` |
| 14 | Keywords next to `$ref` | Always dropped. **Wrong today** for 3.1. | Always kept. `is_nullable` ignores them in 3.0. |
| 15 | `properties: {x: true}` | **Wrong today.** Crashes. | `True` |
| 16 | Responses are dictionaries in an operation, but models in `components` | Two code paths | One type |
| 17 | Parameters on the path | Merged by Cicerone, and the path's parameter wins. **Wrong today.** | `operations()` |
| 18 | A parameter with `content` and no `schema` | Kept as a dictionary only inside an operation | `parameter.content` |
| 19 | `$ref` to a parameter that is also a `$ref` | **Wrong today.** Gives a parameter with no name. | `deref` |
| 20 | `$ref` chains for responses and request bodies | Followed by hand | `deref` |
| 21 | Component names with `/`, written as `~1` | **Wrong today.** Not found. | `component_name` |
| 22 | `$ref` to `#/components/schemas/A/properties/k` | **Wrong today.** Gives a class name that does not exist. | `component_name` is `None`, and `deref` gives the schema |
| 23 | `$ref` to a schema under `paths` | `typing.Any` | `deref` gives the schema |
| 24 | A path item that is a `$ref` | **Wrong today.** The path has no operations. | `operations()` |

Clientele 4.1 adds one more group: `itemSchema`, `contentSchema`, `contentMediaType`, and `x-` keys on a media type. All are typed fields or `extensions` here. 4.1 stays on Cicerone 0.3.0 and does not wait for this work.

## Features that Cicerone does not have today

| Feature | Decision |
| --- | --- |
| OpenAPI 3.2: `query`, `additionalOperations`, `itemSchema`, `$self`, `mediaTypes`, nested tags, device login | Include |
| All JSON Schema 2020-12 keywords, and boolean schemas | Include |
| `to_dict()` | Include. The main check depends on it. |
| A list of what is wrong in a document, and a strict mode | Include |
| `operations()`, `deref`, `walk` and `component_name` | Include. Clientele writes each of these by hand today. |
| References to other local files | Include, as the last step before release |
| References to URLs | Later. It is a security decision, and nothing we parsed needs it. |
| `$id`, `$anchor` and `$dynamicRef` as reference targets | Later. The fields are typed. In 2,210 files, at most 4 have `$id`, and none have the other two. |
| Merge of `allOf`, conversion of Swagger 2.0, Overlay and Arazzo documents | No |

## Steps

Each step is one pull request, and it ends with checks that run.

| Step | Repository | Work | Finished when |
| --- | --- | --- | --- |
| 1 | cicerone | The checks, before the code. A script for checks 1, 2 and 4 on both collections at fixed commits. Tests for the 24 rows above. Keep the OpenAPI tables, the examples and `clientele_smoke.py`. | The checks run and fail, because the code does not exist |
| 2 | cicerone | Delete the old package and its unit tests. Add `models.py`, `yaml.py` and `parse.py`. | Checks 1 to 4 pass on all files |
| 3 | cicerone | `refs.py` and the methods on the document | The 24 rows pass. Every `$ref` in the collections resolves, or is on a reviewed list. |
| 4 | clientele | Save the code that Clientele generates for all its fixtures and for 200 files from the collections. Do this after 4.1 merges, and before other changes. | The saved output is in CI |
| 5 | clientele | Generate from the models. Delete `cicerone_compat.py`. | Each difference from step 4 is one of the "wrong today" rows, and a person has reviewed it |
| 6 | cicerone | References to local files. Docs and changelog. | Test files with several documents pass |
| 7 | both | Release Cicerone 0.5.0, then the Clientele version that uses it | Paul publishes |

Step 5 runs against a Cicerone branch. A mistake in the methods then shows before the release, not after it.

## Guardrails

- Write the check first. Do not change a check and the code that it tests in the same commit.
- Never write expected output with Cicerone.
- Do not add a file to a list of exceptions without a reason next to it.
- A new required dependency, or a hand-written parser for one object, needs Paul's approval.
- Do not fetch a URL that is inside a document.
- No aliases for old names. Clientele is the only known user, and it pins `cicerone==0.3.0`. The new release breaks nobody until they upgrade.
- Fast checks run on each pull request, with 300 files. The full collections run each week and before a release.

## Decisions

| Decision | Reason |
| --- | --- |
| Rewrite, and do not finish the October plan | The prototype passes more checks with less code. The October plan carries the old parser through 19 of its 37 steps. |
| Validate, repair, and validate again | The October design gave a context object to each parser. Pydantic already reports the location of each error. |
| Combine files into one document | The October design kept many documents and a location for each object. One document is simpler for each consumer. |
| No URL references in this release | The October spec had them, off by default. |
| `parse_file`, `parse_url`, `parse_text`, `parse_dict` | Approved in October |
| Version 0.5.0, Python 3.11 and later, `pydantic>=2.12` | Approved in October, and the same floors as Clientele |
| Pydantic required, PyYAML optional | Paul, 29 December 2026 |

## Not proven yet

- The prototype has no `deref`, no `operations()` and no support for several files.
- The Jentic result is from a sample of 240 files.
- The prototype follows 99.98% of the 931,709 references in APIs.guru to an object of the expected type. In the other 145, the target is an object of another type, or is under an untyped key. Step 3 must handle them with `resolve(ref, type)`.
- In the prototype, an absent list is `None`. The spec asks for an empty list.
- Memory use was not measured.
- Nobody has run Clientele on the new models.

## Changes during the build

| The spec said | What was built | Why |
| --- | --- | --- |
| Release 0.5.0 | Release 1.0.0 | Paul's decision on 29 December 2026: it completely replaces the old library |
| The full collections run each week | They run on each pull request that changes the code, and there is no sample in CI. They are also a verification skill, `.claude/skills/verify-cicerone` | Paul asked for both. The documents are cached, so the long download happens once. |
| 1,000 lines in total | About 1,350 | The models have one line for each of 464 OpenAPI fields. The repair and the local files needed more than the prototype had. |
| `refs.py` has pointers, `resolve` and local files | `document.py` (the root and its methods), `pointers.py`, `repair.py` and `files.py` | `files.py` and `parse.py` both repair, and one file would import itself |
| `spec.problems` has what recovery removed | It also has references with no target, and required fields that are missing | A reader of the list wants all of them |
| Each untyped key is on a reviewed list | A key fails the check when 3 or more providers have it | Most of these keys are a typing mistake in one document, and a list of them tells nobody anything |
| Every `$ref` resolves, or is on a reviewed list | The script looks for the target in the source without Cicerone. A target that is not there needs no entry. | Some documents refer to things that they do not have |
| Step 4 waits for Clientele 4.1, and the saved output is in CI | The two versions were compared with a script on 226 documents. Clientele's tests cover each row of the table. | 4.1 is only a spec at this time. Saved output of 226 clients is a large diff to review at each change of a template. |
| `component_name` is `None` for a reference to something deeper | If that place is only a `$ref` to a component, it gives the name of that component | Clientele lost the class name without this |

Answers to "Not proven yet":

- All 10,129 documents were checked on 29 December 2026. 10,117 parse, and all of these give back their exact source. The other 12 are not valid YAML or have no usable `openapi` or `info`. `scripts/corpus_exceptions.toml` has each one with its reason.
- That run found one real loss of data, in 6 documents: an unknown key `ref` or `additional_properties` has the same name as a Python attribute. It is fixed, and has a test.
- 2,663,159 references: 9,073 have no target in their document, and 110 point to an object of another type. All others resolve.
- Clientele runs on the new models. 201 of 226 generated clients are the same, byte for byte. The other 25 are different because of a "wrong today" row, or because the order of two content types was random before.
- `deref`, `operations()` and local files are built, and have tests.
- An absent list is an empty list.
- Memory use was still not measured.
