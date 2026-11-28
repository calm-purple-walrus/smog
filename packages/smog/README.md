# smog

The core runs Python scripts that measure a codebase and report whether it
meets your standards. It works without a language plugin.

## How the core works

A **codebase** is a folder or a Git revision. A **target** is something in it
that you assess: the whole codebase, a file, a folder, or a plugin's target,
such as a Rust function.

Your script defines the checks:

- `@measurement` calculates a value for a codebase or target. Smog calculates
  it when first called and reuses the result for that codebase and target
  during the run.
- `@score` returns a `Score` between 0 and 1, where 1 is best. Scores keep
  their source measurements so the report can explain what lowered them.
- `@policy` checks one codebase and yields `Warn` or `Block` findings.
- `@gate` compares `base` and `head` and yields findings about the change.

The CLI loads your script, runs its policies or gates, and prints a report.
A warning does not fail the command. A blocker or evaluation error does.
Measurements and scores run only when your checks call them; decorating a
function alone does not evaluate it. Results are not kept between runs.

## Warn about long files

Use Python 3.13 or later and `uv`. From the Smog checkout root, save this as
`policy.py`:

```python
from smog import Warn, files, measurement, policy


@measurement
def line_count(codebase, file):
    return file.lines


@policy
def short_python_files(codebase):
    for file in files(codebase):
        if file.path.suffix == ".py" and line_count(codebase, file) > 300:
            yield Warn(file, f"{line_count(codebase, file)} lines; target is 300")
```

Run it against a folder:

```sh
uv run --package smog smog policy --head=/path/to/repository policy.py
```

`files(codebase)` supplies file paths and text. In a Git repository it excludes
ignored files. This example counts physical lines, including comments and
blank lines. A Python file with 350 lines produces a warning; the command
still succeeds. Replace `Warn` with `Block` to make the check fail instead.

## Score the files

Append this to `policy.py`. It uses `line_count` from the first example:

```python
from smog import Linear, Score, score


@score
def file_health(codebase, file):
    return Score.factor(line_count.result(codebase, file), Linear(300, 600))


@score
def health(codebase):
    return Score.weighted_mean(
        [(file_health(codebase, file), max(file.lines, 1)) for file in files(codebase) if file.path.suffix == ".py"]
    )


@policy
def healthy_python_files(codebase):
    if any(file.path.suffix == ".py" for file in files(codebase)):
        result = health(codebase)
        if result.value < 0.8:
            yield Warn(codebase, f"file health is {result.value:.2f}; target is 0.80")
```

`line_count(...)` returns the number; `line_count.result(...)` returns the
recorded observation required by `Score.factor`. `Linear(300, 600)` gives
files of at most 300 lines a score of 1. Beyond that, the score falls
exponentially to about 0.37 at 600 lines, then continues falling.

`health` averages file scores, weighting them by line count (at least 1 for
empty files). The policy skips codebases with no Python files because a
weighted mean needs at least one positive weight.

Show every evaluated measurement and score, including checks that passed:

```sh
uv run --package smog smog policy --full --filter=all --head=/path/to/repository policy.py
```

## Block a drop in health

Append a gate to the same script:

```python
from smog import Block, gate


@gate
def health_does_not_drop(base, head):
    if not all(any(f.path.suffix == ".py" for f in files(c)) for c in (base, head)):
        return
    before = health(base).value
    after = health(head).value
    if after < before:
        yield Block(head, f"file health dropped from {before:.2f} to {after:.2f}")
```

Compare two folders:

```sh
uv run --package smog smog gate --base=/path/to/base --head=/path/to/head policy.py
```

The gate skips the comparison if either folder has no Python files. Otherwise,
any drop blocks the change. To allow a budget of 0.02 score points per change,
use `if after < before - 0.02:`.

You can also pass Git revisions. Run this from the repository being assessed,
using the absolute path to your Smog checkout and policy script:

```sh
uvx --from /path/to/smog/packages/smog smog gate --base=main --head=HEAD /path/to/policy.py
```

Omit `policy` or `gate` to run both. `--head` defaults to the current folder;
when gates need a base and none is given, Smog uses the merge base with `main`.
The default report shows scores and one logical line per warning, without raw
measurement tables. Compact diagnostic rows fit the terminal width, up to 120 columns. Long rows end
with `...`; `--full` shows the untruncated content.
Use `@policy(name="Tests define behavior")` or `@gate(name="Changed tests define behavior")`
for readable labels. Bare decorators still use the function name.

Write a short actionable `Warn(target, message, details="...")` message and put
supporting evidence in `details`. For existing multiline messages, the default
report shows the first nonempty line. `--full` shows complete messages, details,
grouped members, and selected measurements; add `--filter=all` for every computed
measurement and passed check. Scores and their contributor diagnostics remain
visible without `--full`.

Interactive text output shows a transient progress bar with `[completed/total]`
for the selected policies and gates, followed by the currently evaluating check’s
display name. The bar clears before the report. Redirection and
`--json` disable it. Policies can record additional progress with
`logging.getLogger(__name__).info(...)`.
`--log` shows that progress after the report, along with each distinct dependency
log warning. Both stay hidden by default. `--json` retains complete finding
messages and details, selected measurements, warning logs, and progress logs;
`--full` does not change JSON. JSON keeps the function identifier as `name` and
includes the human label as `display_name`.

Every completed CLI run saves a readable, unfiltered JSON report under
`.local/smog/reports/run-<unique-id>.json` in the current directory, including
failed runs and findings yielded before a check failed. It retains every computed
measurement, full finding messages and details, and collected logs. Text output
prints the saved path; JSON output includes it as `report_path`. If saving fails,
Smog reports the error on stderr and sets `report_path` to null in JSON. The
exit status is 2 when saving fails. Generated reports are excluded from Smog’s
file inputs; add `.local/` to your repository’s ignore file to keep them out of Git.

Exit status is 0 on success, 1 for blockers or evaluation errors, and 2 for
failures that prevent a run.

## Run independent work concurrently

Use the same decorators with `async def` for measurements, scores, policies,
and gates that await work. Call an async measurement with `await review(code,
file)`; use `await review.result(code, file)` when constructing a score from its
recorded observation. Ordinary `def` functions keep their existing behavior.

An async function does not automatically run all its calls concurrently. A
policy can use a task group to start independent reviews together and cancel
the remaining reviews if one fails:

```python
import asyncio

from smog import Warn, files, policy


@policy
async def reviewed_files(code):
    targets = list(files(code))
    async with asyncio.TaskGroup() as group:
        pending = [group.create_task(review(code, file)) for file in targets]
    for file, task in zip(targets, pending):
        for warning in task.result().warnings:
            yield Warn(file, warning)
```

Here `review` is an async measurement supplied by your script; see the
[agent example](../smog-agents/README.md) for a complete review measurement.
The CLI command stays the same. Smog runs rules in declaration order; each rule
chooses which work to start concurrently.

Within a run, duplicate calls for the same measurement and target share pending
work and reuse completed results. Cancelling one caller does not cancel a review
another caller is still awaiting. Smog cancels and waits for unfinished work
before completing a failed rule or leaving the run.

For direct Python use outside the CLI, `Run(...)` remains synchronous and
`await Run(...).arun(...)` runs inside an existing event loop. When calling
measurements directly, use `async with Evaluation():` (imported from `smog`) to
share pending work across calls. An isolated async measurement call creates its
own scope if none exists.

## Use external analysis tools

For an example using external analysis tools with the core, see
[UB mode with Smog](../../examples/ub_mode/README.md).

## Add a plugin

Plugins supply data to the same measurements, policies, and gates:

- [Rust examples](../smog-rs/README.md): inspect functions and choose build settings.
- [Agent examples](../smog-agents/README.md): turn structured answers into checks.
