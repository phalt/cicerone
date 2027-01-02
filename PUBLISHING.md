---
title: Release cicerone
description: Release a new version of cicerone to GitHub, the docs site and PyPI.
output_path: logs/release-<VERSION>.md
inputs:
  - name: VERSION
    description: The version to release, e.g. 1.0.0
    pattern: '^\d+\.\d+\.\d+$'
  - name: UV_PUBLISH_TOKEN
    description: PyPI API token for cicerone
    secret: true
---

# Publishing

cicerone is released with this [paulrun](https://github.com/phalt/paulrun)
runbook:

```sh
uv tool install paulrun
paulrun check PUBLISHING.md
paulrun --dry PUBLISHING.md
paulrun PUBLISHING.md
```

You can also follow it by hand: each step's commands are in the order they run.

Before you start, make sure `CHANGELOG.md` has a section for the release,
headed `## <version>` or `## <version> UNRELEASED`. The changelog can be
committed already, or left uncommitted to go in with the version.

Each run is recorded in `logs/release-<version>.md`, which git ignores.

If a step fails after the tag is pushed, do the remaining steps by hand. The
first step stops when the tag already exists.

## Check before releasing

Releases are made from an up-to-date `main`, with nothing left uncommitted
except the changelog, for a version that hasn't been released yet.

```sh run
git switch main
git pull origin main
git fetch --tags

if [ -n "$(git status --porcelain -- . ':!CHANGELOG.md')" ]; then
  echo "Commit or stash these changes first:"
  git status --short
  exit 1
fi
if git rev-parse --quiet --verify "refs/tags/<VERSION>" > /dev/null; then
  echo "Tag <VERSION> already exists"
  exit 1
fi
if ! grep -qxF -e "## <VERSION>" -e "## <VERSION> UNRELEASED" CHANGELOG.md; then
  echo "CHANGELOG.md has no '## <VERSION>' section"
  exit 1
fi
```

```confirm
Check that the latest runs on main passed, including "10,000 OpenAPI documents":
https://github.com/phalt/cicerone/actions?query=branch%3Amain
```

## Run the checks

The same checks CI runs, before anything changes.

```sh run
uv run ruff format --check cicerone tests
uv run ruff check .
make ty
make test
```

## Update the version

`pyproject.toml` holds the version. `uv version` sets it and updates `uv.lock`
to match. It changes nothing when the version is already set. The changelog's
`UNRELEASED` heading, if it has one, becomes just the version.
`docs/CHANGELOG.md` includes `CHANGELOG.md`, so it needs no change.

```sh run
uv version <VERSION>
```

```python run
import os
import re
from pathlib import Path

version = os.environ["VERSION"]
changelog = Path("CHANGELOG.md")
heading = rf"^## {re.escape(version)} UNRELEASED$"
changelog.write_text(re.sub(heading, f"## {version}", changelog.read_text(), flags=re.MULTILINE))
```

```sh run
git status --short
```

```confirm
Check the list above. Only pyproject.toml, uv.lock and CHANGELOG.md can be in
it. It is empty when <VERSION> was already set on main.
```

## Commit and push

There's nothing to commit when the version was already set on `main`.

```sh run
git add pyproject.toml uv.lock CHANGELOG.md
if git diff --cached --quiet; then
  echo "Nothing to commit"
else
  git commit -m "version <VERSION>"
fi
git push origin main
```

## Tag the release

Push only this tag, so that no other local tag goes with it.

```sh run
git tag <VERSION>
git push origin <VERSION>
```

## Create the GitHub release

These are the release notes, from `CHANGELOG.md`:

```python run
import os
import re
from pathlib import Path

version = re.escape(os.environ["VERSION"])
changelog = Path("CHANGELOG.md").read_text()
notes = re.search(rf"^## {version}\n(.*?)(?=^## |\Z)", changelog, re.MULTILINE | re.DOTALL)
print(notes.group(1).strip())
```

```confirm
Create a release on GitHub from tag <VERSION>:
https://github.com/phalt/cicerone/releases/new?tag=<VERSION>

Title it <VERSION>, paste in the release notes above, and mark it as the
latest release.
```

## Publish the documentation

Takes about 5-10 minutes to deploy fully.

```sh run
make deploy-docs
```

## Release to PyPI

`uv publish` uploads everything in `dist/`, so clear it out first.

```sh run
rm -rf dist
# uv publish reads the token from $UV_PUBLISH_TOKEN.
make release
```
