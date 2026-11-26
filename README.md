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

Smog shows the results of measurements marked `@measurement(always_print=True)` first. For each blocker
and warning it prints the policy or gate name, the first paragraph of its docstring, the affected target,
and the finding. Use `--filter all` to include passed checks and other measurement results. Use `--log`
to list individual diagnostic warnings below the report.

Use `--json` for machine-readable output. Standard output contains one JSON object with the exit code,
measurements, grouped findings, and diagnostic warnings. The same filters apply. Numeric measurements
keep their precision. Use `--filter all` to include every computed measurement.

## Further reading

- [Product requirements](docs/prd.md)
- [Rust policy API and example](packages/smog-rs/README.md)
- [Architecture](docs/architecture.md)
