# Install from GitHub

Use a release tag or full commit hash from the
[Smog repository](https://github.com/calm-purple-walrus/smog/releases).
Install every Smog package from the same revision. No PyPI release is needed.

The commands below use `uv`, Git, and a POSIX shell. Run them in the project
where you keep your policies. Set `SMOG_REV` to the tag or commit you want;
replace the placeholder before running the commands.

## Core

The core requires Python 3.13 or later. This example creates a Python 3.14
environment so you can add plugins later:

```sh
SMOG_REV='<release-tag-or-full-commit-hash>'
SMOG_URL="git+https://github.com/calm-purple-walrus/smog.git@$SMOG_REV"
uv venv --python 3.14 .venv
uv pip install --python .venv/bin/python \
  "smog @ $SMOG_URL#subdirectory=packages/smog"
.venv/bin/smog --help
```

Then run a policy with `.venv/bin/smog policy policy.py`. See the
[core examples](../packages/smog/README.md) for a complete script.

## Add the agent plugin

Using the same `SMOG_URL`:

```sh
uv pip install --python .venv/bin/python \
  "smog @ $SMOG_URL#subdirectory=packages/smog" \
  "smog-agents @ $SMOG_URL#subdirectory=packages/smog-agents"
```

Follow the [agent plugin instructions](../packages/smog-agents/README.md)
to log in to Claude Code or Codex before running policies that ask an agent.

## Add the Python plugin

Choose a Smog revision that includes `smog-py`. The plugin supports Python
3.13 and later. The interpreter running the policy determines which Python
syntax it can parse.

```sh
uv pip install --python .venv/bin/python \
  "smog @ $SMOG_URL#subdirectory=packages/smog" \
  "smog-py @ $SMOG_URL#subdirectory=packages/smog-py"
```

See the [Python policy example](../packages/smog-py/README.md#run-a-python-policy).

## Add the Lean plugin

Choose a Smog revision that includes `smog-lean`. Install the core and plugin
from that revision, and make the target project's Lean toolchain and Lake
available on your path.

```sh
uv pip install --python .venv/bin/python \
  "smog @ $SMOG_URL#subdirectory=packages/smog" \
  "smog-lean @ $SMOG_URL#subdirectory=packages/smog-lean"
```

Run the [Lean policy examples](../packages/smog-lean/README.md) on a trusted
Lake project.

## Add the Rust plugin

The Rust plugin requires Python 3.14 and compiles its Rust-analyzer bindings
from source. Install Rust 1.100.0 through rustup and a C linker first. The
project being analyzed also needs its own Rust toolchain and an up-to-date
`Cargo.lock`.

```sh
rustup toolchain install 1.100.0 --profile minimal --component rust-src
BINDINGS_REV='1f2658637e29472b1714cafc57a6b1b9c0e278e5'
uv pip install --python .venv/bin/python \
  "smog @ $SMOG_URL#subdirectory=packages/smog" \
  "smog-rs @ $SMOG_URL#subdirectory=packages/smog-rs" \
  "rust-analyzer @ git+https://github.com/calm-purple-walrus/py-rust-analyzer.git@$BINDINGS_REV"
```

This bindings commit matches this version of the installation guide. When
upgrading Smog, use the bindings pin documented at the chosen Smog revision.
The core and bindings URLs must be explicit: installing a plugin alone does
not tell the installer where to find these unpublished packages.

To use multiple plugins, run their installation commands with the same
`SMOG_URL`. See the [Rust examples](../packages/smog-rs/README.md).

## Reproduce an installation

Pin a full commit hash when you need an exact source revision. The GitHub
release tag selects the same code for all Smog packages. Python package
metadata currently remains at `0.1.0` and does not identify the Git revision.
Other dependencies can still change unless you lock them too.

After installing the packages you need, save the resolved dependencies:

```sh
uv pip freeze --python .venv/bin/python > requirements.lock
```

Recreate the environment with `uv venv --python 3.14 .venv`, then:

```sh
uv pip sync --python .venv/bin/python requirements.lock
```

These commands use direct Git dependencies. They do not depend on the
development workspace's `tool.uv.sources` settings.
