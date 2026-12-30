# Cicerone

**Battle-tested against 10,000 real-world OpenAPI documents.**

Cicerone turns an OpenAPI 3 document into nested, typed Pydantic objects. `to_dict()` returns the original document.

[![Package version](https://img.shields.io/pypi/v/cicerone?color=%2334D058&label=latest%20version)](https://pypi.org/project/cicerone)
![Python versions](https://img.shields.io/badge/python-3.11+-blue)
![PyPI - License](https://img.shields.io/pypi/l/cicerone)
[![10,000 OpenAPI documents](https://github.com/phalt/cicerone/actions/workflows/documents.yml/badge.svg?branch=main)](https://github.com/phalt/cicerone/actions/workflows/documents.yml)
[![codecov](https://codecov.io/github/phalt/cicerone/graph/badge.svg?token=BAQE27Z4Y7)](https://codecov.io/github/phalt/cicerone)

## Install

```sh
uv add "cicerone[yaml]"
```

Or use `pip install "cicerone[yaml]"`. Pydantic is the only dependency. The `yaml` extra adds PyYAML, so leave it out if you read only JSON.

## Example

```python
import cicerone

spec = cicerone.parse_file("openapi.yaml")

user = spec.components.schemas["User"]
print(user.required)  # => ['id', 'username', 'email']
print(user.properties["email"].format)  # => email

for endpoint in spec.operations():
    print(endpoint.method, endpoint.path, endpoint.operation.operation_id)
# => GET /users listUsers
# => POST /users createUser
# => GET /users/{userId} getUser
```

Cicerone reads OpenAPI 3.0, 3.1 and 3.2. Each field in those specifications is a typed Python attribute, and so is each keyword of JSON Schema 2020-12.

## Tests on public documents

GitHub Actions checks 10,129 public documents on each pull request that changes the code. They come from [APIs.guru](https://github.com/APIs-guru/openapi-directory) and [Jentic](https://github.com/jentic/jentic-public-apis):

| Check | Result |
|---|---|
| `to_dict()` returns the exact source after a parse | 10,117 of 10,117 |
| `deref()` returns a typed object for each `$ref` with a correct target | 2,653,976 references |
| A copy with wrong values in random places keeps all its data, or raises a Cicerone error | 17,322 copies |

The other 12 documents raise an error. They have invalid YAML, a missing or wrong required field such as `info.version`, or no OpenAPI 3 version. [This file](https://github.com/phalt/cicerone/blob/main/scripts/corpus_exceptions.toml) gives the reason for each one.

## Follow a reference

Cicerone keeps each `$ref` as it is, so you can read the name of its target. `deref()` returns the target:

```python
users = spec.paths["/users"].get.responses["200"].content["application/json"].schema_
print(users.items.ref)  # => #/components/schemas/User
print(spec.deref(users.items) is user)  # => True
```

## Find mistakes in a document

`problems` lists each mistake that Cicerone finds, with its location. You can still read the rest of the document:

```python
data = {
    "openapi": "3.1.0",
    "info": {"title": "Shop", "version": "1"},
    "components": {"schemas": {"Order": {"title": "Order", "required": True}}},
}
shop = cicerone.parse_dict(data)

print(shop.problems[0])  # => #/components/schemas/Order/required: Input should be a valid list
print(shop.components.schemas["Order"].title)  # => Order
print(shop.to_dict() == data)  # => True
```

With `strict=True`, a document that has mistakes raises a `ParseError`.

## Documentation

Read [the guide](https://phalt.github.io/cicerone/guide/).

[Clientele](https://github.com/phalt/clientele) uses Cicerone to generate typed API clients.
