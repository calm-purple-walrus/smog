"""The complexity and the line count that `RustAnalyzer` counts for each function."""

from smog_rs.domain.expressions import MacroInvocation, Node
from smog_rs.domain.rust import Function, Rust
from tests.test_support.reads import function_at

MODULE = "geometry::measures"


def measures(rust: Rust, name: str) -> tuple[int | None, int | None]:
    """The complexity and the line count of the function of the module `measures`."""
    function = function_at(rust, f"{MODULE}::{name}")
    return function.complexity, rust.lines_of(function)


def unavailable_expansions(function: Function) -> list[str]:
    assert function.body is not None
    unavailable: list[str] = []
    pending: list[Node] = [function.body]
    while pending:
        node = pending.pop()
        if isinstance(node, MacroInvocation):
            if node.expansion is None:
                unavailable.append(node.path)
            else:
                pending.extend(node.expansion)
        else:
            pending.extend(node.children)
    return unavailable


def test_the_complexity_starts_at_1_and_each_branch_adds_1(read: Rust) -> None:
    assert measures(read, "plain")[0] == 1
    assert measures(read, "branches")[0] == 3  # if, else if
    assert measures(read, "loops")[0] == 3  # for and while; a loop is no branch
    assert measures(read, "matching")[0] == 3  # a match with several arms, and a guard
    assert measures(read, "one_arm")[0] == 1
    # `let ... else` adds nothing, `if let` and `while let` add 1 each, and one of two returns is taken off.
    assert measures(read, "conditions")[0] == 2


def test_the_ways_out_of_a_function_are_taken_off_its_complexity(read: Rust) -> None:
    # A `?`, an `if` and a `return` in a function that returns a `Result`: 1 + 2 - 2.
    assert measures(read, "fallible")[0] == 1
    # Three `?` in a function that returns an `Option`: 1 + 3 - 3 // 2.
    assert measures(read, "optional")[0] == 3
    # `.await` twice, an `if` and a `return`: 1 + 3 - 1 // 2.
    assert measures(read, "waits")[0] == 4


def test_a_closure_an_async_block_and_a_function_in_the_body_count_for_themselves(read: Rust) -> None:
    assert measures(read, "with_a_closure")[0] == 1
    assert measures(read, "spawns")[0] == 1


def test_a_macro_call_counts_as_the_code_it_expands_to(read: Rust) -> None:
    # `assert!` holds an `if`, `matches!` a `match`, and `vec!` is given an `if`.
    assert measures(read, "with_macros")[0] == 4


def test_the_lines_of_a_function_are_those_with_code_between_the_braces_of_its_body(read: Rust, tested: Rust) -> None:
    assert measures(read, "plain")[1] == 1
    assert measures(read, "branches")[1] == 7
    assert measures(read, "on_one_line")[1] == 1
    assert measures(read, "empty") == (1, 0)
    # Neither the comments, the blank lines nor the blank line inside the text. A statement under a false `cfg` is
    # written in the body, and counts with its attribute.
    assert measures(read, "counted_lines")[1] == measures(tested, "counted_lines")[1] == 8
    # What a function in the body holds is among the lines of the body.
    assert measures(read, "with_a_closure")[1] == 4
    # clippy counts the lines of the braces of an `async fn`.
    assert measures(read, "waits")[1] == 7


def test_a_function_under_an_attribute_macro_is_counted_as_it_is_written(read: Rust) -> None:
    assert measures(read, "under_an_attribute_macro") == (2, 4)
    # The macro puts the body into a closure that it calls. What is written still counts.
    assert measures(read, "rewritten_by_an_attribute_macro") == (2, 4)


def test_code_that_a_cfg_switches_off_in_the_read_adds_no_complexity_but_its_lines_count(
    read: Rust, tested: Rust
) -> None:
    # Without tests, the two `if` under `cfg(not(test))` count. With tests, the one under `cfg(test)`.
    assert measures(read, "with_test_code") == (3, 9)
    assert measures(tested, "with_test_code") == (2, 9)


def test_a_function_with_cases_is_one_function_and_a_test_for_each_case(tested: Rust) -> None:
    assert measures(tested, "tests::with_cases") == (2, 3)
    with_cases = function_at(tested, f"{MODULE}::tests::with_cases")
    assert len(with_cases.tests) == 2 and {test.place for test in with_cases.tests} == {with_cases.place}
    # The module and the function that the macro makes for each case are not read.
    assert [function.path for function in tested.functions if "with_cases" in function.path] == [
        f"{MODULE}::tests::with_cases"
    ]
    assert [module.path for module in tested.modules if "with_cases" in module.path] == []


def test_a_test_and_a_function_in_test_code_are_counted_too(tested: Rust) -> None:
    assert measures(tested, "tests::a_test_is_counted_too") == (2, 3)
    for function in tested.functions:
        lines = tested.lines_of(function)
        if function.body is None or function.span.from_expansion:
            assert lines is None and function.complexity is None
        else:
            assert lines is not None and lines >= 0
            if function.complexity is None:
                assert unavailable_expansions(function)
            else:
                assert function.complexity >= 1
    slow = function_at(tested, "geometry::tests::fails")
    assert unavailable_expansions(slow) == []
    assert (slow.complexity, tested.lines_of(slow)) == (1, 1)
