# Smog

Smog runs code quality policies written in Python. A policy checks one version of a codebase. A merge gate
compares two versions. Both can report warnings or block a change.

## Run a policy

Save this example as `policy.py`. It warns about Python files longer than 500 lines.

```python
from smog import Warn, files, policy


@policy
def long_python_files(codebase):
    """Keep Python files at or below 500 lines."""
    for file in files(codebase):
        if file.path.suffix == ".py" and file.lines > 500:
            yield Warn(file, f"{file.lines} lines")
```

From the root of this checkout, run the policy with uv and Python 3.13 or later.

```sh
uvx --from ./packages/smog smog policy --head=/path/to/repository policy.py
```

Warnings allow the run to pass. A blocker or an error in a policy or gate gives exit status 1.
If Smog cannot start the run, it exits with status 2.

By default Smog shows codebase scores, scores that changed between revisions, failed scores, and scores
associated with visible findings. Use `--filter all` to see every recorded score.
The first line gives the verdict, the overall score when there is one, and the warning count.
A comparison shows the base score when it differs. Below the score, Smog lists the measurements
that would improve it most if they reached their targets.
Measurements marked `@measurement(always_print=True)` also appear by default.
Use `--filter all` to include passed checks and other measurement results. Use `--log` to list log warnings.

Use `--json` to print one JSON report to stdout. It includes the filtered findings and measurements,
the exit code, startup errors, and individual log warnings. Numeric scores retain their precision.
Measurements with values outside JSON’s types use their text representation.

## Further reading

- [Product requirements](docs/prd.md)
- [Rust policy API and example](packages/smog-rs/README.md)
- [Agent policy API and example](packages/smog-agents/README.md)
- [Architecture](docs/architecture.md)
