# UB mode with Smog

[policy.py](policy.py) applies Uncle Bob's UB mode checks to reports from his
tools. It uses only Smog's core and an EDN parser; no language plugin is needed.

This example is based on [UB mode](https://github.com/unclebob/ub-mode)
by Robert C. Martin (Uncle Bob). UB mode is
[MIT-licensed](https://github.com/unclebob/ub-mode/blob/master/LICENSE).
The Smog policy implementation is original code covered by
[Smog's dual license](../../README.md#license); the upstream tools retain
their own licenses.

## What UB mode does

UB mode is an agent skill with three phases: make the change work, improve
its structure and tests, then follow practices for logs, context, and commits.
It combines instructions such as test-first development with tool checks.
Its CRAP rule says: “Reduce each function under CRAP 10”.
[Source: UB mode skill](https://github.com/unclebob/ub-mode/blob/master/SKILL.md).

| Tool | UB mode requirement | Smog example |
| --- | --- | --- |
| Crapper | Every function has CRAP below 10 | Block at 10 or above |
| Dryer | Remove duplicates with similarity at least 0.8 | Block at 0.8 or above |
| Mutator | Cover uncovered code, kill surviving mutants, delete dead code | Block reported uncovered or surviving mutants; dead-code decisions still need review |

These policies check one codebase against fixed thresholds. Smog's `@gate`
compares two codebases, so it is not needed here. Allowing a score to drop
within a budget would change UB mode's rules.

## Generate the reports

Install Python 3.13 or later and `uv`. Check out
[crapper](https://github.com/unclebob/crapper),
[dryer](https://github.com/unclebob/dryer), and
[mutator](https://github.com/unclebob/mutator) into sibling directories;
mutator expects `../crapper`. Follow their language-specific setup instructions.
The tools run tests and may install coverage dependencies.

Run the following in the project being assessed, replacing `/path/to/tools`.
Start with a fresh `.metrics` directory: archive existing reports first.
Do not change source or tests between generating the reports and running Smog.

```sh
(
    set -e
    /path/to/tools/crapper/crapper
    /path/to/tools/dryer/dryer --threshold 0.8
    mutation_status=0
    /path/to/tools/mutator/mutator --mutate-all || mutation_status=$?
    case "$mutation_status" in
        0|3) ;; # Complete run; status 3 means survivors for Smog to report.
        *) exit "$mutation_status" ;;
    esac
)
```

Only continue if that command succeeds. Do not use `--scan`, `--changed`, or
`--no-coverage`: this example expects a complete analysis of the selected
project with coverage. Upstream tools still exclude some files and constructs.

Crapper writes `.metrics/crap.edn`. CRAP combines cyclomatic complexity `CC`
and coverage fraction `c`: `CC² × (1 − c)³ + CC`. Its report stores coverage
as a percentage and the calculated CRAP value. This example reads that value;
missing coverage (`nil` CRAP) fails the policy. Smog's Rust cognitive complexity
is a different metric and is not substituted here.
[Crapper report format](https://github.com/unclebob/crapper#snapshot).

Dryer writes `.metrics/dry.edn`. Its score measures shared structural
fingerprints. Set `--threshold 0.8` explicitly: the tool defaults to 0.82,
which would miss part of UB mode's range. Its minimum-size filters still apply.
[Dryer options and report](https://github.com/unclebob/dryer#run).

Mutator writes `.metrics/mutate/*.edn`. The example checks each form's
surviving and uncovered counts, rather than relying on its exit code alone.
The tool counts test failures and timeouts as kills; a kill is not proof of
a useful assertion. Failed baseline tests can leave previous reports intact,
which is why fresh reports and successful commands matter.
[Mutator behavior and reports](https://github.com/unclebob/mutator#run).

## Run the Smog policies

From the Smog checkout root:

```sh
uvx --from ./packages/smog --with edn-format smog policy \
    --head=/path/to/project examples/ub_mode/policy.py
```

Smog exits with status 1 for a blocker or evaluation error, and 0 otherwise.
For example, CRAP `10`, similarity `0.8`, and one surviving mutant each
produce a blocker. CRAP `9.9`, no duplicate candidates, and all mutants
killed pass. Missing reports, invalid values, and incomplete mutation counts
fail; zero mutation sites produce a warning.

`crap_results` is a cached Smog measurement. The three `@policy` functions
turn observations into `Block` findings. Findings refer to the codebase and
name the function or duplicate locations in their messages. Reports are read
directly from disk, even when `.metrics` is ignored by Git.

To report warnings without blocking, change the three `yield Block` calls
to `yield Warn`. The script already imports `Warn`. This makes the checks
less strict than UB mode; malformed or missing reports still fail.

## What remains outside this example

The script cannot check whether reports cover every relevant function or
match the current source. Generate them in the same CI job before Smog, and
check which code the tools exclude. The script fails if a CRAP report is empty
or mutation forms are missing. If your project has no code a tool can analyze,
remove that policy from the script.

Reports do not prove that tests were written first, a design models its domain,
or a refactoring preserved intended behavior. Keep those UB mode instructions
in the agent workflow and check whether they were followed. You can ask an
agent through `smog-agents` to review the code, but its answer is not proof.

Sources checked on 2026-11-28. This example implements report checks, not the
entire UB mode workflow.
