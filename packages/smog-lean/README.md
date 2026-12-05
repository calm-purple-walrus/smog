# smog-lean

This optional plugin supplies Lean targets and measurements to the
[core's policies, scores, and gates](../smog/README.md). Policies are Python
scripts that inspect a Lake project using its own Lean compiler.

## Run a Lean policy

Use Python 3.14 or later and `uv` for the Smog workspace. Put `lake` on your
`PATH` and install the toolchain named in the project's `lean-toolchain` file.
Read only trusted projects. Loading a Lake configuration and elaborating Lean
source can execute project code.

From the Smog checkout root, save this policy as `lean_policy.py`. It warns
when a theorem's written proof exceeds 50 lines of code.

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

```sh
uv run --package smog-lean --no-dev smog policy --full --head=/path/to/lake/project lean_policy.py
```

`lines_of(theorem)` counts physical lines containing proof tokens, including
the opening `by`. Blank lines, comment-only lines, and lines containing only
the theorem statement contribute zero. For a Lake project in a subdirectory,
use `lean(codebase, "subdirectory")`.

## Inspect a proof dependency

The [workshop theorem](tests/fixtures/workshop/src/Main.lean) uses `simp`:

```lean
theorem implicitProof (α : Nat) : ⟪α⟫ = α := by simp
```

A policy can inspect the written tactic through `theorem.written_body` on a
default read. To find the lemma that `simp` used, request elaborated proof
terms. This policy reports `Main::implicitProof` because its proof term
contains the imported lemma `Probe.unwrap`.

```python
from smog import Warn, policy
from smog_lean import lean


@policy
def uses_unwrap(codebase):
    for theorem in lean(codebase, bodies=True).theorems:
        proof = theorem.elaborated_body
        if proof is not None and "Probe.unwrap" in proof.used_constants():
            yield Warn(theorem, "Proof uses Probe.unwrap")
```

## Limitations

- The model includes modules from the root package's configured libraries and
  executables. Lake resolves imported dependencies, but their modules are
  outside the model. Generated auxiliary declarations such as recursors are omitted.
- `project.tests` discovers written `#guard` and `#guard_msgs` commands.
  Each nested guard has its own entry.
- `project.suppressions_in(file)` reports explicit `set_option linter.* false`
  settings. Use `module.lint_settings_at(decl.place)` to account for scope and
  later overrides. These queries cover settings written in Lean source.
