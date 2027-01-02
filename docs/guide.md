# Guide

The examples use [this document](https://github.com/phalt/cicerone/blob/main/tests/fixtures/petstore_openapi3.yaml).

## Install

```sh
pip install cicerone           # reads JSON
pip install "cicerone[yaml]"   # reads JSON and YAML
```

## Parse a document

```python
import cicerone

spec = cicerone.parse_file("openapi.yaml")
print(spec.openapi, spec.info.title)  # => 3.0.0 Test API
```

| Function | Input |
| --- | --- |
| `parse_file(path)` | A JSON or YAML file. The name does not matter. |
| `parse_url(url, timeout=10)` | An `http` or `https` address |
| `parse_text(text)` | A JSON or YAML string |
| `parse_dict(data)` | Data that is already loaded. Its keys must be strings, as they are in JSON. |

Swagger 2.0, and any other version that is not 3.0, 3.1 or 3.2, raises `UnsupportedVersionError`. Text that is not JSON or YAML raises `ParseError`.

## Read the objects

Each object has the fields of the same object in the OpenAPI specification, in snake case. Names that Python reserves end with `_`.

| In the document | In Python |
| --- | --- |
| `operationId` | `operation_id` |
| `$ref`, `$defs` | `ref`, `defs` |
| `in`, `not`, `if`, `else`, `$id` | `in_`, `not_`, `if_`, `else_`, `id_` |
| `schema` | `schema_` |

Paths, responses and callbacks are dictionaries:

```python
operation = spec.paths["/users"].get
print(operation.summary)  # => List all users
print(list(operation.responses))  # => ['200']
```

An absent list or map is empty, and an absent value is `None` or the default that OpenAPI gives it. There is one exception. `operation.security` is `None` when the operation uses the security of the document, and `[]` when it has no security.

These objects do not change after the parse.

### Schemas

A schema can also be `True` or `False`. A type checker asks you to handle that:

```python
schema = spec.components.schemas["User"]
if isinstance(schema, cicerone.Schema):
    print(schema.types, list(schema.properties)[:2])  # => ['object'] ['id', 'username']
```

- `schema.types` is always a list. OpenAPI 3.1 permits `type: [string, "null"]`.
- `schema.has_default` and `schema.has_const` are true for `default: null` and `const: null` too.
- `spec.is_nullable(schema)` is one answer for `nullable: true`, a `"null"` type, and a null member in `anyOf` or `oneOf`.

### Tuples

OpenAPI 3.1 and later describe a tuple with `prefixItems`, one schema for each position. `items` is for the values after them, and `False` means that no more are allowed:

```python
data = {
    "openapi": "3.1.0",
    "info": {"title": "Maps", "version": "1"},
    "components": {
        "schemas": {"Place": {"type": "array", "prefixItems": [{"type": "string"}, {"type": "integer"}], "items": False}}
    },
}
place = cicerone.parse_dict(data).components.schemas["Place"]
print([item.type for item in place.prefix_items])  # => ['string', 'integer']
print(place.items)  # => False
```

A shorter array is also valid, unless `minItems` is set.

### Extensions

```python
data = {
    "openapi": "3.1.0",
    "info": {"title": "Shop", "version": "1", "x-team": "sales"},
}
print(cicerone.parse_dict(data).info.extensions)  # => {'x-team': 'sales'}
```

Other keys that OpenAPI does not define are in `model_extra`.

## Go through all operations

`spec.operations()` gives each operation with everything that applies to it:

```python
for endpoint in spec.operations():
    print(endpoint.method, endpoint.path, [p.name for p in endpoint.parameters])
# => GET /users ['limit']
# => POST /users []
# => GET /users/{userId} ['userId']
```

| Field | Content |
| --- | --- |
| `path`, `method`, `operation` | `method` is upper case |
| `parameters` | The parameters of the operation and of its path, with references followed. The operation's own parameter replaces one with the same `name` and `in` on the path. |
| `security` | The operation's own, or the document's |
| `servers` | The operation's own, the path's, or the document's |

## Follow references

A `$ref` stays in the object. You choose when to follow it, so you can still see the name:

```python
items = operation.responses["200"].content["application/json"].schema_.items
print(items.ref)  # => #/components/schemas/User
print(spec.component_name(items.ref))  # => ('schemas', 'User')
print(spec.deref(items) is spec.components.schemas["User"])  # => True
```

- `spec.deref(node)` follows chains of references. It returns `node` when `node` is not a reference.
- `spec.resolve("#/components/schemas/User", cicerone.Schema)` does the same for a string.
- A reference with no target, or with a target of another type, raises `RefError`.
- OpenAPI 3.0 ignores the fields next to a schema `$ref`, and later versions use them. Cicerone always keeps them.

### Several files

`parse_file` follows a `$ref` to another file in the same folder, or below it. The target becomes a component, so the result is one document, and `spec.to_dict()` is the combined document.

Cicerone does not load a URL that is inside a document, or a file outside the folder. Such a reference is in `spec.problems`. It also does not resolve `$anchor`, `$dynamicRef`, or a `$ref` that uses an `$id` or the document's own `$self`.

## Find mistakes

Many public documents have mistakes. Cicerone takes a wrong value out, tells you about it, and keeps the rest:

```python
data = {
    "openapi": "3.1.0",
    "info": {"title": "Shop", "version": "1"},
    "components": {"schemas": {"Order": {"title": "Order", "required": True}}},
}
broken = cicerone.parse_dict(data)
print(broken.components.schemas["Order"].title)  # => Order
print(broken.problems[0])  # => #/components/schemas/Order/required: Input should be a valid list
print(broken.to_dict() == data)  # => True
```

Each problem has a `pointer`, a `message` and the `value`. With `strict=True`, a document that has problems raises a `ParseError`, and the error has all of them.

This is not a full validator. It finds wrong types, required fields that are missing, and references with no target. It does not check rules between fields, such as a path parameter that is not in its path. A document with more than about 250 schemas inside each other has a problem at that depth.

## Go through all objects

```python
schemas = [pointer for pointer, node in spec.walk() if isinstance(node, cicerone.Schema)]
print(schemas[0])  # => #/paths/~1users/get/parameters/0/schema
```
