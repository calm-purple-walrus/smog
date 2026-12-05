# smog-py

This optional plugin supplies Python targets and measurements to the
[core's policies, scores, and gates](../smog/README.md). It reads Python
source without importing the target project or running its tests.

## Run a Python policy

Use Python 3.14 or later and `uv`. From the Smog checkout root, save this
policy as `python_policy.py`. It warns when a function body exceeds 50 lines
of code.

```python
from smog import Warn, policy
from smog_py import python


@policy
def long_functions(codebase):
    project = python(codebase)
    for function in project.functions:
        lines = project.lines_of(function)
        if lines is not None and lines > 50:
            yield Warn(function, f"{lines} lines")
```

```sh
uv run --package smog-py --no-dev smog policy --full --head=/path/to/python/project python_policy.py
```

`lines_of(function)` counts physical lines containing body tokens, including
nested definitions. It excludes the function's own decorators, signature, and
leading docstring. Blank and comment-only lines outside literals contribute
zero. A multiline string in the body counts every line it occupies.

## Select source roots

By default, `python(codebase)` reads the `.py` files in Smog's file inventory
and treats the codebase folder as the import root. For a `src` layout, use
`python(codebase, source_roots="src")`: this reads files under `src/` and
gives `src/app/client.py` the module name `app.client`. To include a sibling
test directory, use `python(codebase, source_roots=("src", "tests"))`.

## Limitations

### Declarations and imports

- Repeated names in one scope receive suffixes in source order. Reordering
  them can affect comparisons across revisions.
- `project.import_references` identifies local modules. In `from pkg import name`,
  `name` could refer to an attribute or a submodule. Ambiguous matches stay unresolved.

### Nesting and complexity

Both measurements stop at nested functions, classes, and lambdas.
The [loop policy](examples/loop_policy.py) shows how to inspect a function body directly.

- `function.nesting` starts at zero and measures the deepest statement block.
  Sibling branches share a level. A `match` adds a level for the case list and
  another for the case body. Comprehensions add no depth.
- `function.complexity` starts at one. Each `if`, `elif`, conditional expression,
  loop, exception handler, and explicit `await` adds one, as does each
  comprehension generator or filter. Each case guard adds one. A `match`
  with multiple cases adds one more.

### Tests and suppressions

- Test discovery follows conventional pytest filenames and names and recognizes
  explicit `unittest.TestCase` subclasses. A parameterized test has one record.
  Literal parameter lists determine its case count. Dynamic lists leave it unknown.
  Custom collection rules and decorator aliases are outside this analysis.
- `project.suppressions_in(file)` reports written `# noqa` and `# type: ignore`
  directives. Project-level lint configuration is outside its scope.
