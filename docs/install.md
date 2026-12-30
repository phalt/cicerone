# 🏗️ Install

Cicerone needs Python 3.11 or later. Its only dependency is Pydantic 2.12 or later. To read YAML documents too, install the `yaml` extra, which adds PyYAML.

## With pip

```sh
pip install cicerone           # reads JSON
pip install "cicerone[yaml]"   # reads JSON and YAML
```

## With uv

```sh
uv add cicerone
uv add "cicerone[yaml]"
```
