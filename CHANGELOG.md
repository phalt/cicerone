# Change log

## 1.0.0

This is a complete rewrite. All names changed. 0.4.0 and 0.5.0 were never released, so this list compares with 0.3.0.

### New

- Every field of OpenAPI 3.0, 3.1 and 3.2 is typed, and every keyword of JSON Schema 2020-12.
- `spec.to_dict()` gives back the document, and it is equal to the source.
- `spec.problems` has the mistakes in a document. One wrong value no longer stops the parse. `strict=True` raises an error for them.
- `spec.operations()` gives each operation with the parameters, security and servers that apply to it.
- `spec.deref()` and `spec.resolve()` follow references, chains and deep pointers, and decode `~1`, `~0` and `%7B`.
- `spec.is_nullable()`, `spec.component_name()` and `spec.walk()`.
- `parse_file` follows references to other files in the same folder.
- Boolean schemas, such as `additionalProperties: false`.
- Tuples: `schema.prefix_items` has the schemas in `prefixItems`. Suggested by [@mskrip](https://github.com/mskrip) in [#30](https://github.com/phalt/cicerone/pull/30).

### Changed

- PyYAML is optional. Install `cicerone[yaml]` to read YAML.
- YAML follows the YAML 1.2 rules, as OpenAPI requires. `no` is text, `200:` is the key `"200"`, and `version: 1.10` stays `1.10`.
- Swagger 2.0 raises `UnsupportedVersionError`. It was reported as OpenAPI 3.0.0.
- An operation's parameter replaces the path's parameter with the same `name` and `in`. Both were in the list.
- Python 3.11 and Pydantic 2.12 are the oldest versions.

### From 0.3.0

| 0.3.0 | 1.0.0 |
| --- | --- |
| `from cicerone import parse` | `import cicerone` |
| `parse_spec_from_file`, `parse_spec_from_url`, `parse_spec_from_dict` | `parse_file`, `parse_url`, `parse_dict` |
| `parse_spec_from_json`, `parse_spec_from_yaml` | `parse_text` |
| `spec.version` | `spec.openapi` |
| `spec.raw` | `spec.to_dict()` |
| `spec.components.get_schema("User")` | `spec.components.schemas["User"]` |
| `spec.resolve_reference(ref)` | `spec.resolve(ref, cicerone.Schema)` |
| `spec.operation_by_operation_id("x")` | `next((e.operation for e in spec.operations() if e.operation.operation_id == "x"), None)` |
| `path_item.operations["get"]` | `path_item.get`, or `path_item.operations["GET"]` |
| `schema.model_extra["enum"]` | `schema.enum` |

## 0.3.0

- Fixed path-level parameters not being merged into operation parameters.

## 0.2.0

- Added the OpenAPISpec object model. Traverse OpenAPI specifications as pydantic models - covers 100% of the OpenAPI specification.
- Added parser functions for loading specs from files, URLs, JSON, YAML, and dictionaries.
- Added support for OpenAPI 3.0.x and higher specifications.
- Added comprehensive tests for parsing real-world OpenAPI schemas.
- Added comprehensive test suite for OpenAPI example schemas.
- Added reference navigation API for resolving $ref references in OpenAPI specifications
- Full support for JSON Pointer syntax in references

## 0.1.0

- Initial version
