# 📜 Cicerone

[![Package version](https://img.shields.io/pypi/v/cicerone?color=%2334D058&label=latest%20version)](https://pypi.org/project/cicerone)
![PyPI - License](https://img.shields.io/pypi/l/cicerone)
![OpenAPI Compatibility](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/phalt/cicerone/main/.github/compatibility.json)

Cicerone turns an OpenAPI 3 document into nested Pydantic objects, and loses nothing.

```sh
pip install "cicerone[yaml]"
```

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

- **Every field is typed**: OpenAPI 3.0, 3.1 and 3.2, and all keywords of JSON Schema 2020-12.
- **Nothing is lost**: `spec.to_dict()` is equal to your document, also when the document has mistakes.
- **Mistakes are reported**: `spec.problems` says what is wrong, and where. The rest of the document still works.
- **Tested on real documents**: about 10,000 public OpenAPI files, and every example in the OpenAPI specification.
- **One dependency**: Pydantic. Reading YAML needs PyYAML, which is the `yaml` extra.

Read [the guide](https://phalt.github.io/cicerone/guide/).
