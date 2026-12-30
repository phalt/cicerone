# Cicerone

**Battle-tested against 10,000 real-world OpenAPI documents.**

Cicerone turns an OpenAPI 3 document into nested, typed Pydantic objects. `to_dict()` gives you the original document back.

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

Every field has a type, so your editor completes it and your type checker checks it. Cicerone reads OpenAPI 3.0, 3.1 and 3.2, and all keywords of JSON Schema 2020-12.

## Tested on the documents that people publish

Each pull request that changes the code runs against 10,129 public documents, from [APIs.guru](https://github.com/APIs-guru/openapi-directory) and [Jentic](https://github.com/jentic/jentic-public-apis):

| Check | Result |
|---|---|
| Parse, then `to_dict()` gives back the exact source | 10,117 of 10,117 |
| Each `$ref` with a correct target gives a typed object | 2,653,976 references |
| Copies with wrong values in random places don't crash it or lose data | 8,661 copies |

The other 12 documents raise an error: the YAML is broken, a required field such as `info.version` is missing or wrong, or the document is not OpenAPI 3. [Each one is listed](https://github.com/phalt/cicerone/blob/main/scripts/corpus_exceptions.toml) with its reason.

## Follow a reference

A `$ref` stays in place, so you still see the name. Follow it when you want the object:

```python
users = spec.paths["/users"].get.responses["200"].content["application/json"].schema_
print(users.items.ref)  # => #/components/schemas/User
print(spec.deref(users.items) is user)  # => True
```

## Real documents have mistakes

Cicerone reports each mistake, and where it is. The rest of the document still works:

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

To refuse such a document, use `strict=True`.

## Documentation

Read [the guide](https://phalt.github.io/cicerone/guide/).

[Clientele](https://github.com/phalt/clientele) uses Cicerone to generate typed API clients.
