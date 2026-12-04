# Lean frontend feasibility test

Run `python3 check.py` here with Python 3 and the pinned Lean 4.36.0 toolchain
available through elan. The script builds two Lake modules and runs
`Extract.lean` separately on each under `lake env`. Inspect the raw results
in `.lake/Base.json` and `.lake/Client.json`.

Run this only on trusted code. The extractor enables module initializers, and
elaboration can execute project code.

## What the test checks

- A notation introduced in Base survives in the parsed commands of both modules.
  Every token matches its UTF-8 slice. The checks convert selected offsets to
  one-based character columns, including after a supplementary Unicode character.
- One notation command produces three generated definitions sharing a range.
- The unqualified `unwrap` in an `exact` tactic resolves to `Probe.unwrap`
  in Base. The same constant occurs in the elaborated proof produced by
  `simp`, with no written occurrence there.
- Raw elaboration records include duplicate occurrences and declaration names.

## Scope

The JSON is an experimental format. The reference scan selects original
identifiers whose term is a constant. It does not classify binders, resolve
local variables, or capture all uses of notation and tactics. The declaration
scan includes only local constants with recorded ranges. Type and value
constants are direct occurrences in elaborated expressions. They do not
describe the tactic search or transitive dependencies.

The original two-module probe uses LF line endings, top-level module names,
built imports and default compiler options.

Run `uv run --locked python experiments/lean-frontend/check_expressions.py`
from the workspace root to check the elaborated types and proofs against the
Python domain model. The probe's optional `--expressions` flag includes full
theorem terms. This check compares the constants found by traversing each
Python expression with Lean's own `Expr.getUsedConstants` result.

## Checking the packaged reader

The integration tests exercise the public reader, the policy CLI and the two
Lean helpers bundled with `smog-lean`. To repeat the compatibility check from
the workspace root with the three toolchains installed in elan, run:

```sh
for version in 4.35.0 4.36.0 4.37.0-rc1; do
  ELAN_TOOLCHAIN="leanprover/lean4:v$version" uv run --locked pytest -ra packages/smog-lean || exit 1
done
```

All 30 package tests passed on each of the three versions, including a proof
with 1,200 nested applications and a shared subterm. Lean 4.35 includes
whitespace before the closing `-/` in a declaration's
documentation string. The adapter trims trailing spaces and newlines to match
Lean 4.36. The raw comment and its source span retain the written text.

### Measuring a real project

The benchmark uses Plausible's library and its test library at their pinned
Lean version. Build both first to keep the initial Lake build out of the
timings. From the Smog workspace root on Linux, run:

```sh
project="$(mktemp -d)/plausible"
git clone https://github.com/leanprover-community/plausible "$project"
git -C "$project" checkout --detach dfa4f38190d07c37e315953e08b90fe2d95b3c24
(cd "$project" && lake build Plausible PlausibleTest)
uv sync --locked
/usr/bin/time -v .venv/bin/python experiments/lean-frontend/measure_project.py "$project"
/usr/bin/time -v .venv/bin/python experiments/lean-frontend/measure_project.py "$project" --bodies
```

Each command starts a fresh Python process, times one `lean(codebase, ...)`
call, then repeats the same call on the same `Codebase` and checks that it
returns the identical model. Source lines include blank and comment lines.
Declaration counts include constructors and fields.

On Linux x86-64 (AMD EPYC 7543P, CPython 3.14.3, Lean 4.35.0), both reads
covered all 28 modules, 4,218 physical source lines and 379 declarations.

| Read mode | First read | Same-codebase repeat | Elaborated bodies | Peak RSS (KiB) |
|---|---:|---:|---:|---:|
| Default | 121.908 s | 27 µs | 0 | 2,494,804 |
| `bodies=True` | 124.132 s | 28 µs | 275 | 2,498,904 |

The timings precede the documentation whitespace fix and the switch to
indexed expression tables. These are single
observations, with the default run first and Lake build
artifacts available to both. GNU time reports the largest process RSS seen
for the run, including children. The reader invokes Lake once for the module
inventory and twice per module for setup and extraction, or 57 invocations
for this project. A second policy using the same read mode on the same
`Codebase` reuses the result.
