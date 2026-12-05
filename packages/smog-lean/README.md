# smog-lean

This optional plugin supplies Lean targets and measurements to the
[core's policies, scores, and gates](../smog/README.md). Write a policy in
Python and use `lean(codebase)` to read a Lake project with its own Lean
compiler. Use it on trusted projects. Loading a Lake configuration and
elaborating Lean source can execute project code.

## Run a Lean policy

Use Python 3.14 or later and `uv` for the Smog workspace. The plugin itself
requires Python 3.13 or later. Put `lake` on your path and install the
toolchain named in the project's `lean-toolchain` file. The bundled workshop
uses Lean 4.36.0.

This policy warns when a theorem's written proof exceeds 50 lines of code.

```python
from smog import Warn, policy
from smog_lean import lean


@policy
def long_proofs(codebase):
    project = lean(codebase)
    for theorem in project.theorems:
        lines = project.lines_of(theorem)
        if lines is not None and lines > 50:
            yield Warn(theorem, f"Proof has {lines} lines of code (limit 50)")
```

From the Smog checkout root, run the [included policy](examples/long_proofs.py)
against the workshop. Its proofs are short enough to pass. The second policy
reports the unrestricted `simp` in `Main::implicitProof`.

```sh
project=packages/smog-lean/tests/fixtures/workshop
uv run --locked --package smog-lean --no-dev smog policy --full --head="$project" packages/smog-lean/examples/long_proofs.py
uv run --locked --package smog-lean --no-dev smog policy --full --head="$project" packages/smog-lean/examples/prefer_simp_only.py
```

Set `project` to your own Lake root to use the same commands there. For a
Lake project below a Smog codebase root, use `lean(codebase, "subdirectory")`.
The reader follows the root package's configured libraries and executables.
Lake resolves their imports, including dependencies. The model contains the
selected root-package modules. A Lake setup or elaboration error fails the read.

## Declarations, syntax and dependencies

The [workshop's Main module](tests/fixtures/workshop/src/Main.lean) contains this theorem:

```lean
theorem implicitProof (α : Nat) : ⟪α⟫ = α := by simp
```

| Policy question | Where to look | What the workshop returns |
|---|---|---|
| Which declaration should receive a warning? | `lean.py` · the theorem's `path` | `Main::implicitProof` |
| Which tactic did the author write? | `syntax.py` · the theorem's `written_body` | A `By` node containing a `Simp` tactic with `only == False` |
| Which lemma did Lean use to prove it? | `expressions.py` · the theorem's `elaborated_body.used_constants()` | The set includes `Probe.unwrap`, a simp lemma from the imported module |

The declaration and its written syntax are available on a default read.
Pass `bodies=True` to inspect the proof term. On that term, `descendants()`
visits every occurrence, while `unique_descendants()` visits each shared
subterm once by object identity. Both start with the term's children.

- `project.declarations` includes written definitions, theorems, axioms,
  instances, inductives and their constructors, and structures and classes
  with their fields. For example, a policy can iterate `project.inductives`
  and report a finding on a particular constructor. Generated auxiliary
  constants such as recursors are omitted.
- `written_type` and `written_body` expose the parsed syntax. Use
  `descendants()` to walk it, including custom notation, and
  `project.file(span.file).text_of(span)` to recover the exact source.
  Spans use one-based lines and character columns and an exclusive end.
  The [simp policy](examples/prefer_simp_only.py) matches a typed tactic node.
- `module.references` records written global identifier uses resolved by
  Lean. To inspect constants introduced by elaboration, such as a lemma
  chosen by `simp`, use `lean(codebase, bodies=True)` and traverse the
  theorem's `elaborated_body`. Elaborated types are available on a default
  read. `used_constants()` reports direct occurrences in an expression.
  See the [dependency policy](examples/audit_unwrap_dependencies.py).

## Counting rules

- `project.lines_of_code(file_or_span)` counts each physical line touched by
  a code token once. Blank and comment-only lines between tokens contribute
  zero. Each line inside a multiline literal counts, including blank lines.
- `project.lines_of(theorem)` counts tokens in the written body, including
  the opening `by`. A one-line `by trivial` counts as one. Lines containing
  only the theorem statement contribute zero. A declaration with no available
  written body gives `None`. This measurement works on a default read.

## Tests and suppressions

`project.tests` and `project.tests_in(file)` enumerate written `#guard` and
`#guard_msgs` commands in source order within each module. Nested guards have
their own entries. This inventory covers those two assertion commands.

`project.suppressions_in(file)` lists explicit false settings of boolean
`linter.*` options, including ones later overridden. To ask which written
settings apply to a declaration, use `module.lint_settings_at(decl.place)`.
It accounts for file, section, namespace, command, term and tactic scope,
including explicit re-enables. Defaults, Lake options and linter-set
membership are outside this source query.

## Toolchain compatibility and cost

The package suite passed on Lean 4.35.0, 4.36.0 and 4.37.0-rc1. The reader
uses Lean frontend APIs and parser node kinds that can change between
releases. On a prebuilt 28-module Plausible checkout the first read took
about two minutes. Policies that share the same `Codebase`, project root
and body setting reuse the model. See the [compatibility checks and benchmark](../../experiments/lean-frontend/README.md#checking-the-packaged-reader).
