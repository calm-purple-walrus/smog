"""The functions, traits and implementations that `RustAnalyzer` reads."""

import logging
from pathlib import Path

import pytest

from smog.domain.codebase import Codebase
from smog.domain.paths import CodebasePath
from smog_rs.adapters.rust_analyzer import RustAnalyzer
from smog_rs.domain.rust import Rust
from tests.test_support.reads import function_at, implementation_at, paths, type_at
from tests.test_support.rust import DEFAULT, LIB
from tests.test_support.workspaces import at, package

FUNCTIONS = "crates/geometry/src/functions.rs"
MODULE = "geometry::functions"


def test_a_function_is_placed_at_its_name(read: Rust, workshop: Codebase) -> None:
    assert function_at(read, f"{MODULE}::number").place == at(workshop, FUNCTIONS, "number", "fn number()")
    assert function_at(read, f"{MODULE}::later").place == at(workshop, FUNCTIONS, "later", "async fn later()")
    assert function_at(read, f"{MODULE}::generic").place == at(workshop, FUNCTIONS, "generic", "fn generic<T")
    # A raw name is placed at its `r`, and named without the `r#`.
    assert function_at(read, f"{MODULE}::match").place == at(workshop, FUNCTIONS, "r#match")
    # A column counts characters: `ä` and `→` are several bytes each.
    wide = function_at(read, f"{MODULE}::after_wide_characters").place
    assert wide == at(workshop, FUNCTIONS, "after_wide_characters") and wide.column == 17


def test_a_function_returns_a_type_or_nothing(read: Rust) -> None:
    assert function_at(read, f"{MODULE}::nothing").returns is None
    returned = function_at(read, f"{MODULE}::number").returns
    assert returned is not None and (returned.text, returned.path) == ("u32", "u32")
    handed_out = function_at(read, f"{MODULE}::hands_out").returns
    assert handed_out is not None and handed_out.path == "core::option::Option<&mut i32>"
    assert handed_out.contains_mutable_reference
    made = function_at(read, "<geometry::types::Point>::origin").returns
    assert made is not None and read.definition_of(made) is type_at(read, "geometry::types::Point")


def test_the_error_of_a_function_is_what_its_result_fails_with(read: Rust) -> None:
    problem = type_at(read, "geometry::types::Problem")
    fallible = function_at(read, f"{MODULE}::fallible")
    assert fallible.returns is not None and fallible.error is not None
    assert fallible.returns.path == "core::result::Result<geometry::types::Point, geometry::types::Problem>"
    assert read.definition_of(fallible.error) is problem
    # A `Result` behind an alias, and what an `async fn` gives once awaited.
    error = function_at(read, f"{MODULE}::through_an_alias").error
    assert error is not None and read.definition_of(error) is problem
    assert (error := function_at(read, f"{MODULE}::later").error) is not None and error.path == "core::fmt::Error"
    # `Self::Error` is the type that the implementation sets.
    tried = function_at(read, "<geometry::types::Pair as core::convert::TryFrom<&geometry::types::Shape>>::try_from")
    assert tried.returns is not None and tried.error is not None
    assert (tried.returns.text, tried.error.text) == ("Result<Pair, Problem>", "Problem")
    assert read.definition_of(tried.error) is problem
    assert function_at(read, f"{MODULE}::number").error is None
    assert function_at(read, f"{MODULE}::hands_out").error is None


def test_a_trait_of_the_workspace_has_its_path_and_its_required_and_provided_functions(read: Rust) -> None:
    [crate] = [crate for crate in read.crates if crate.name == "geometry"]
    assert {trait.path for trait in crate.traits} == {"geometry::Named", f"{MODULE}::Area", "geometry::spacing::Spaced"}
    assert function_at(read, f"{MODULE}::Area::area").body is None
    assert [str(function.path) for function in read.functions if function.name in ("area", "doubled")] == [
        "<geometry::types::Shape as geometry::functions::Area>::area",
        "<alloc::vec::Vec<T, alloc::alloc::Global> as geometry::functions::Area>::area",
        f"{MODULE}::Area::area",
        f"{MODULE}::Area::doubled",
    ]
    assert read.implementation_of(function_at(read, f"{MODULE}::Area::doubled")) is None


def test_an_implementation_has_its_type_its_trait_and_its_functions(read: Rust) -> None:
    point, shape = type_at(read, "geometry::types::Point"), type_at(read, "geometry::types::Shape")
    # Two `impl Point` blocks, in two modules, are one place for functions.
    inherent = [each for each in read.implementations if each.path == "<geometry::types::Point>"]
    assert [(read.definition_of(each.type), read.trait_of(each)) for each in inherent] == [(point, None), (point, None)]
    modules = {module.path: module for module in read.modules}
    assert inherent[0] in modules["geometry::functions"].implementations
    assert inherent[1] in modules["geometry::types"].implementations
    assert paths(read.methods_of(point)) == [
        "<geometry::types::Point>::x",
        "<geometry::types::Point>::set_x",
        "<geometry::types::Point>::is_hidden",
        "<geometry::types::Point>::origin",
    ]
    area = implementation_at(read, "<geometry::types::Shape as geometry::functions::Area>")
    [crate] = [crate for crate in read.crates if crate.name == "geometry"]
    assert read.definition_of(area.type) is shape and area.trait_path == f"{MODULE}::Area"
    assert read.trait_of(area) in crate.traits
    assert area in modules["geometry::functions"].implementations
    assert [read.implementation_of(function) for function in area.functions] == [area]


def test_an_implementation_of_a_trait_from_outside_names_the_trait_and_its_arguments(read: Rust) -> None:
    made = implementation_at(read, "<geometry::types::Point as core::convert::From<geometry::types::Pair>>")
    trait = read.trait_of(made)
    assert trait is not None and (trait.path, trait.name) == ("core::convert::From", "From")
    assert [read.definition_of(each) for each in made.trait_arguments] == [type_at(read, "geometry::types::Pair")]
    tried = implementation_at(read, "<geometry::types::Pair as core::convert::TryFrom<&geometry::types::Shape>>")
    assert tried.trait_path == "core::convert::TryFrom"
    assert [argument.path for argument in tried.trait_arguments] == ["&geometry::types::Shape"]
    deref = implementation_at(read, "<geometry::types::Pair as core::ops::deref::Deref>")
    assert deref.trait_path == "core::ops::deref::Deref" and deref.trait_arguments == ()
    assert deref in read.implementations_of(type_at(read, "geometry::types::Pair"))


def test_an_implementation_that_a_derive_writes_has_no_functions(read: Rust) -> None:
    derived = type_at(read, f"{MODULE}::Derived")
    implementations = read.implementations_of(derived)
    assert sorted((each.trait_path, len(each.functions)) for each in implementations if each.trait_path) == [
        ("core::clone::Clone", 0),
        ("geometry::Named", 0),
    ]
    assert [
        function.name for function in read.functions if function.name in ("clone", "name") and function.body is not None
    ] == []


def test_what_a_body_declares_is_not_read(read: Rust) -> None:
    declared = [function.path for function in read.functions if function.path.startswith(f"{MODULE}::outer")]
    assert declared == [f"{MODULE}::outer"]
    assert [function.path for function in read.functions if function.name in ("helper", "get")] == []


ALIASES = """use std::ops::Add;

pub struct Pair;
pub struct Problem;
pub struct Other;

pub mod first {
    pub trait Convert {
        type Error;
        fn convert(&self) -> Result<u8, Self::Error>;
    }
}

pub mod second {
    pub trait Convert {
        type Error;
        fn convert(&self) -> Result<u8, <super::Pair as super::first::Convert>::Error>;
    }
}

pub trait Parse<'a, const N: usize, T = Self> {
    type Error;
    fn parse(&self, from: &'a T) -> Result<[u8; N], Self::Error>;
}

impl first::Convert for Pair {
    type Error = Problem;

    fn convert(&self) -> Result<u8, Self::Error> {
        Err(Problem)
    }
}

impl second::Convert for Pair {
    type Error = Other;

    fn convert(&self) -> Result<u8, <Pair as first::Convert>::Error> {
        Err(Problem)
    }
}

impl<'a> Parse<'a, 4> for Pair {
    type Error = Problem;

    fn parse(&self, _: &'a Pair) -> Result<[u8; 4], Self::Error> {
        Err(Problem)
    }
}

impl<'a> Parse<'a, 8> for Pair {
    type Error = Other;

    fn parse(&self, _: &'a Pair) -> Result<[u8; 8], Self::Error> {
        Err(Other)
    }
}

impl TryFrom<Vec<u8>> for Pair {
    type Error = Problem;

    fn try_from(_: Vec<u8>) -> Result<Self, Self::Error> {
        Err(Problem)
    }
}

pub trait Split<const BY: char> {
    type Error;
    type ErrorKind;
    fn split(&self) -> Result<Self::ErrorKind, Self::Error>;
    fn kinds(&self) -> Box<dyn Iterator<Item = Self::ErrorKind>>;
}

impl Split<','> for Pair {
    type Error = Problem;
    type ErrorKind = Other;

    fn split(&self) -> Result<Self::ErrorKind, Self::Error> {
        Err(Problem)
    }

    fn kinds(&self) -> Box<dyn Iterator<Item = Self::ErrorKind>> {
        Box::new(std::iter::empty())
    }
}

impl Split<';'> for Pair {
    type Error = Other;
    type ErrorKind = Problem;

    fn split(&self) -> Result<Self::ErrorKind, Self::Error> {
        Err(Other)
    }

    fn kinds(&self) -> Box<dyn Iterator<Item = Self::ErrorKind>> {
        Box::new(std::iter::empty())
    }
}

impl Add for Pair {
    type Output = Result<Pair, Problem>;

    fn add(self, _: Pair) -> Self::Output {
        Err(Problem)
    }
}

impl Add<u8> for Pair {
    type Output = Result<Pair, Other>;

    fn add(self, _: u8) -> Self::Output {
        Err(Other)
    }
}
"""


def test_an_alias_of_an_implementation_is_the_type_it_is_set_to_and_an_alias_of_another_is_not(
    tmp_path: Path, rust_analyzer: RustAnalyzer, caplog: pytest.LogCaptureFixture
) -> None:
    rust = rust_analyzer.code(package(tmp_path, {LIB: ALIASES}), DEFAULT, CodebasePath("Cargo.toml"))
    errors = {
        function.path: function.error and function.error.path
        for function in rust.functions
        if rust.implementation_of(function) is not None
    }
    assert errors == {
        "<app::Pair as app::first::Convert>::convert": "app::Problem",
        # Only the aliases of the implementation itself are replaced, also where two traits have one name.
        "<app::Pair as app::second::Convert>::convert": "<Pair as Convert>::Error",
        # Two implementations of a trait with a lifetime, a const argument and an argument that is left out. Each
        # has its own path.
        "<app::Pair as app::Parse<4, app::Pair>>::parse": "app::Problem",
        "<app::Pair as app::Parse<8, app::Pair>>::parse": "app::Other",
        # A trait that is given a type with an argument that the code leaves out.
        "<app::Pair as core::convert::TryFrom<alloc::vec::Vec<u8, alloc::alloc::Global>>>::try_from": "app::Problem",
        # Two implementations that differ in a character, each with two aliases, one named like the start of
        # the other.
        "<app::Pair as app::Split<','>>::split": "app::Problem",
        "<app::Pair as app::Split<';'>>::split": "app::Other",
        "<app::Pair as app::Split<','>>::kinds": None,
        "<app::Pair as app::Split<';'>>::kinds": None,
        "<app::Pair as core::ops::arith::Add<app::Pair>>::add": "app::Problem",
        "<app::Pair as core::ops::arith::Add<u8>>::add": "app::Other",
    }
    added = function_at(rust, "<app::Pair as core::ops::arith::Add<app::Pair>>::add").returns
    assert added is not None and added.text == "Result<Pair, Problem>"
    split = function_at(rust, "<app::Pair as app::Split<','>>::split").returns
    assert split is not None and (split.text, split.path) == (
        "Result<Other, Problem>",
        "core::result::Result<app::Other, app::Problem>",
    )
    # An alias that a type names which is not made of types stays as rust-analyzer writes it, whatever the
    # functions beside it return.
    kinds = function_at(rust, "<app::Pair as app::Split<','>>::kinds").returns
    assert kinds is not None and "<Pair as Split<','>>::ErrorKind" in kinds.text
    # Each associated type that stays as written is logged as a warning.
    assert sorted({record.getMessage() for record in caplog.records if record.levelno == logging.WARNING}) == [
        "the associated type <Pair as Convert>::Error stays as written: the type it stands for is not read"
    ]


DECLARED_IN_BODIES = """pub struct Shape;

pub fn outer() -> u8 {
    fn inner() -> u8 {
        1
    }
    struct Local;
    trait Shown {}
    inner()
}

const _: () = {
    impl Shape {
        pub fn sides(&self) -> u8 {
            4
        }
    }
};
"""


def test_what_a_block_declares_is_not_read_and_is_logged_as_a_warning(
    tmp_path: Path, rust_analyzer: RustAnalyzer, caplog: pytest.LogCaptureFixture
) -> None:
    rust = rust_analyzer.code(package(tmp_path, {LIB: DECLARED_IN_BODIES}), DEFAULT, CodebasePath("Cargo.toml"))
    assert [function.path for function in rust.functions] == ["app::outer"]
    assert [definition.path for definition in rust.types] == ["app::Shape"]
    assert [record.getMessage() for record in caplog.records if record.levelno == logging.WARNING] == [
        "src/lib.rs:4: inner is declared inside a block and is not read",
        "src/lib.rs:7: Local is declared inside a block and is not read",
        "src/lib.rs:8: a trait is declared inside a block and is not read",
        "src/lib.rs:13: an implementation is declared inside a block and is not read",
        "src/lib.rs:14: sides is declared inside a block and is not read",
    ]


WRITTEN_BY_A_MACRO = """macro_rules! make {
    ($name:ident) => {
        #[allow(dead_code)]
        pub fn $name() -> u8 {
            1
        }

        pub struct Made;
    };
}

make!(made);

pub fn written() {}
"""


def test_what_a_macro_call_writes_is_not_read_and_is_logged_as_a_warning(
    tmp_path: Path, rust_analyzer: RustAnalyzer, caplog: pytest.LogCaptureFixture
) -> None:
    rust = rust_analyzer.code(package(tmp_path, {LIB: WRITTEN_BY_A_MACRO}), DEFAULT, CodebasePath("Cargo.toml"))
    assert [function.path for function in rust.functions] == ["app::written"]
    assert rust.types == ()
    assert rust.files[0].suppressions == ()
    assert sorted(record.getMessage() for record in caplog.records if record.levelno == logging.WARNING) == [
        "app::Made is written by a macro and is not read",
        "app::made is written by a macro and is not read",
        "src/lib.rs:3: a suppression inside a macro definition is not read",
    ]


def test_signatures_and_foreign_items_preserve_written_order_and_types(
    tmp_path: Path, rust_analyzer: RustAnalyzer
) -> None:
    from smog_rs.domain.expressions import MethodCallExpression
    from smog_rs.domain.rust import ExternBlock, Function, Static, TypeAlias

    source = """pub type Shared<T> = Option<T>;
pub struct Number(u32);
impl Number {
    pub fn value(&self, (first, second): (u8, u16)) -> u32 {
        self.0 + first as u32 + second as u32
    }
}
fn call(n: &Number) -> u32 { n.value((1, 2)) }
unsafe extern "C" {
    fn foreign(input: u32) -> u8;
    static mut FLAG: u16;
}
"""
    rust = rust_analyzer.code(package(tmp_path, {LIB: source}), DEFAULT, CodebasePath("Cargo.toml"))
    module = rust.modules[0]
    alias = module.items[0]
    assert isinstance(alias, TypeAlias) and alias.type and alias.type.path == "core::option::Option<T>"
    assert [param.name for param in alias.type_parameters] == ["T"]
    method = function_at(rust, "<app::Number>::value")
    assert method.self_parameter and method.self_parameter.type.path == "&app::Number"
    [parameter] = method.parameters
    assert parameter.type.path == "(u8, u16)"
    assert rust.files[0].text_of(parameter.pattern.span) == "(first, second)"
    caller = function_at(rust, "app::call")
    assert caller.body is not None and isinstance(caller.body.final_expression, MethodCallExpression)
    assert caller.body.final_expression.refers_to == method.path
    block = module.items[-1]
    assert isinstance(block, ExternBlock) and block.abi == "C"
    foreign, flag = block.items
    assert isinstance(foreign, Function) and foreign is function_at(rust, "app::foreign")
    assert foreign.body is None and foreign.returns and foreign.returns.path == "u8"
    assert isinstance(flag, Static) and flag.name == "FLAG" and flag.is_mutable and flag.type.path == "u16"


def test_occurrences_distinguish_shadowed_locals_and_type_parameters(
    tmp_path: Path, rust_analyzer: RustAnalyzer
) -> None:
    source = """fn keep<T>(x: T) -> T {
    let x = x;
    x
}
"""
    rust = rust_analyzer.code(package(tmp_path, {LIB: source}), DEFAULT, CodebasePath("Cargo.toml"))
    file = rust.files[0]
    assert [
        (p.span.start.line, p.declaration.line if p.declaration else None) for p in file.paths if p.segments == ("x",)
    ] == [(2, 1), (3, 2)]
    assert [
        (p.declaration.line, p.declaration.column) if p.declaration else None
        for p in file.paths
        if p.segments == ("T",)
    ] == [(1, 9), (1, 9)]
