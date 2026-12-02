# smog-py

This optional plugin supplies Python targets and measurements to the
[core's policies, scores, and gates](../smog/README.md). It reads Python
source without importing the target project or running its tests.

## Run a Python policy

Use `uv` and Python 3.14 or later for the Smog workspace. The plugin itself
supports Python 3.13 or later. From the Smog checkout root, save the following
as `python_policy.py`.

This policy warns when a function body exceeds 50 lines of code.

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

The report identifies each function over the limit by its file and enclosing
scopes, for example `src/app.py::Client::send`. Warnings alone let the policy
pass. The policy skips functions whose body length is unavailable.

## Select source roots

`python(codebase)` reads the `.py` files in Smog's file inventory and uses
the codebase folder as the import root. For a `src` layout, use
`python(codebase, source_roots="src")`. To include a sibling test directory,
use `python(codebase, source_roots=("src", "tests"))`.

Roots are relative to the codebase. Only files under the selected roots are
read. When roots overlap, the most specific root determines the module name.
For example, with `src` as a root, `src/app/client.py` is `app.client`.

## Counting rules

### Lines of code and function length

- `project.lines_of_code(file_or_span)` counts each physical line touched by
  a code token once. Decorators, signatures, and docstrings count. Blank and
  comment-only lines outside literals are skipped. A multiline string counts
  every line it occupies, including blank lines.
- `file.code_lines(span, excluding=(region,))` returns the line numbers. Each
  excluded span removes tokens fully contained in it. A line still counts if
  another token remains. `file.blank_lines` gives whitespace-only lines
  outside multiline literals.
- `project.lines_of(function)` counts code lines in the body, excluding the
  function's own decorators, signature, and leading docstring. Nested
  definitions count in full. A docstring-only body counts as zero. A one-line
  function such as `def f(): return 1` counts as one. A missing function or
  body span gives `None`.

### Nesting and complexity

Both measurements stop at nested functions, classes, and lambdas. Each named
function is measured separately. Both return `None` when the body is unavailable.

- `function.nesting` measures the deepest statement block. The outer body
  starts at zero. Sibling branches and exception handlers share a level.
  A `match` adds one level for the case list and one for the case body.
  Comprehensions and conditional expressions add no depth.
- `function.complexity` starts at one. Add one for each `if`, `elif`,
  conditional expression, loop, exception handler, and explicit `await`.
  Each generator and each filter in a comprehension or generator expression
  adds one. A `match` adds one if it has multiple cases, plus one per guard.
  `else`, `finally`, `with`, `and`, `or`, `return`, and `raise` add nothing.

For example, `def positive(xs): return [x for x in xs if x > 0]` has body
length 1, nesting 0, and complexity 3.

## Limitations

### Declarations and references

- The running interpreter determines which syntax can be parsed. An unreadable
  file or a syntax error fails the read. Declarations in conditional branches
  are included regardless of which branch would run.
- Gates match declarations by file, enclosing scopes, and name. Repeated
  names get suffixes such as `#2` in source order. Reordering them can change
  which declarations match across revisions.
- `project.import_references` records local matches and possible submodules.
  A name in `from pkg import name` may be a package attribute. The plugin
  leaves ambiguous matches unresolved and does no type inference, general
  name resolution, or cycle analysis.

### Body traversal

`function.body.walk()` yields read-only syntax views in AST field order,
which can differ from source order. By default it yields nested declarations
and lambdas, then skips their children, including decorators and defaults.
Use `enter_scopes=True` to descend. The [loop policy](examples/loop_policy.py)
shows how to match calls and report their exact source spans.

### Tests and suppressions

- `project.tests` uses conventional pytest filenames and test names, including
  direct methods of test classes and explicit `unittest.TestCase` subclasses.
  `project.test_of(function)` returns one record per discovered declaration.
  Stacked literal parameter lists multiply into `case_count`. Dynamic lists
  give `None`.
- Decorators are recognized by their written names. Only unconditional skip
  markers set `is_ignored`. Aliases, conditional skips, expected failures,
  and custom test collection rules are outside this analysis.
- `project.suppressions_in(file)` reports written `# noqa` and
  `# type: ignore` directives, including their codes and file-wide scope.
  Project-level lint configuration is outside this analysis.
