"""The type definitions that `RustAnalyzer` reads, with their fields, variants and type parameters."""

from pathlib import Path

from smog.domain.codebase import Codebase
from smog.domain.paths import CodebasePath
from smog_rs.adapters.rust_analyzer import RustAnalyzer
from smog_rs.domain.rust import Rust
from smog_rs.domain.types import ConstParameter, Kind, Visibility
from tests.test_support.reads import field_of, type_at
from tests.test_support.rust import DEFAULT, LIB, WITH_TESTS
from tests.test_support.workspaces import MANIFEST, at, package, workspace

TYPES = "crates/geometry/src/types.rs"
BY_NAME = (
    "std::collections::hash::map::HashMap<alloc::string::String, core::option::Option<geometry::types::Shape>, "
    "std::hash::random::RandomState, alloc::alloc::Global>"
)


def test_a_type_definition_has_its_kind_and_is_placed_at_its_name(read: Rust, workshop: Codebase) -> None:
    kinds = {name: type_at(read, f"geometry::types::{name}").kind for name in ("Point", "Shape", "Bits", "Marker")}
    assert kinds == {"Point": Kind.STRUCT, "Shape": Kind.ENUM, "Bits": Kind.UNION, "Marker": Kind.STRUCT}
    assert type_at(read, "geometry::types::Point").place == at(workshop, TYPES, "Point", "pub struct Point {")
    assert type_at(read, "geometry::types::Shape").place == at(workshop, TYPES, "Shape", "pub enum Shape {")
    assert type_at(read, "geometry::types::inner::Point").place == at(workshop, TYPES, "Point", "    pub struct Point")
    assert type_at(read, "geometry::types::Marker").fields == ()


def test_a_type_alias_is_no_type_definition(read: Rust) -> None:
    assert [definition.name for definition in read.types if definition.name == "Outcome"] == []


def test_impl_aliases_identify_the_declaration_even_through_a_renamed_import(
    rust_analyzer: RustAnalyzer, tmp_path: Path
) -> None:
    source = """
        pub mod units {
            pub struct Amount<T>(pub T);
            pub type Weight = Amount<u64>;
            pub type Length = Amount<u64>;
        }
        use units::Weight as LocalName;
        pub struct Packet;
        impl From<LocalName> for Packet {
            fn from(_: LocalName) -> Self { Packet }
        }
        impl From<Packet> for units::Length {
            fn from(_: Packet) -> Self { units::Amount(0) }
        }
    """
    read = rust_analyzer.code(package(tmp_path, {LIB: source}), DEFAULT, CodebasePath("Cargo.toml"))
    encode, decode = read.implementations
    (weight,) = encode.trait_arguments
    assert weight.alias_path == "app::units::Weight"
    assert decode.type.alias_path == "app::units::Length"
    assert encode.type.alias_path is None and decode.trait_arguments[0].alias_path is None
    assert weight == decode.type
    assert weight.path == "app::units::Amount<u64>"
    assert read.definition_of(weight) is type_at(read, "app::units::Amount")


def test_mixed_parameters_preserve_declaration_order_on_types_and_impls(
    rust_analyzer: RustAnalyzer, tmp_path: Path
) -> None:
    source = """
        pub struct Buffer<'a, const N: usize, T, const M: usize>(pub &'a T);
        impl<'a, const X: usize, const Y: usize, U> Buffer<'a, X, U, Y> {}
    """
    read = rust_analyzer.code(package(tmp_path, {LIB: source}), DEFAULT, CodebasePath("Cargo.toml"))
    buffer = type_at(read, "app::Buffer")
    (impl,) = read.implementations
    assert [p.name for p in buffer.generic_parameters] == ["N", "T", "M"]
    assert [p.name for p in buffer.generic_parameters if isinstance(p, ConstParameter)] == ["N", "M"]
    assert [p.name for p in impl.generic_parameters] == ["X", "Y", "U"]
    assert [p.name for p in buffer.type_parameters] == ["T"]
    assert [p.name for p in impl.type_parameters] == ["U"]


def test_aliases_follow_trait_argument_positions_past_lifetimes_and_consts(
    rust_analyzer: RustAnalyzer, tmp_path: Path
) -> None:
    source = """
        pub mod shapes {
            pub type Edge = u32;
            pub trait Draw<'a, const N: usize, T, U> {}
        }
        pub struct Canvas;
        impl<'a> shapes::Draw<'a, 3, shapes::Edge, Vec<shapes::Edge>> for Canvas {}
    """
    read = rust_analyzer.code(package(tmp_path, {LIB: source}), DEFAULT, CodebasePath("Cargo.toml"))
    (impl,) = read.implementations
    (trait,) = read.crates[0].traits
    assert [p.name for p in trait.generic_parameters] == ["N", "T", "U"]
    assert [arg.alias_path for arg in impl.trait_arguments] == [None, "app::shapes::Edge", None]


def test_a_field_has_its_name_its_place_and_its_visibility(read: Rust, workshop: Codebase) -> None:
    point = type_at(read, "geometry::types::Point")
    assert [(field.name, field.visibility) for field in point.fields] == [
        ("x", Visibility.PUBLIC),
        ("y", Visibility.IN_THE_CRATE),
        ("z", Visibility.IN_THE_CRATE),
        ("hidden", Visibility.PRIVATE),
    ]
    assert field_of(point, "y").span.start == at(workshop, TYPES, "pub(crate) y: i32")
    # `pub(self)` is seen by the module alone, `pub(in crate::types)` by the module around it.
    inner = type_at(read, "geometry::types::inner::Point")
    assert [field.visibility for field in inner.fields] == [
        Visibility.PUBLIC,
        Visibility.PRIVATE,
        Visibility.IN_THE_CRATE,
    ]


def test_a_positional_field_is_named_by_its_number(read: Rust, workshop: Codebase) -> None:
    pair = type_at(read, "geometry::types::Pair")
    assert [(field.name, field.type.path, field.visibility) for field in pair.fields] == [
        ("0", "u8", Visibility.PUBLIC),
        ("1", "u16", Visibility.PRIVATE),
    ]
    assert field_of(pair, "1").span.start == at(workshop, TYPES, "u16", "pub struct Pair(pub u8, u16);")


def test_an_enum_has_its_variants_with_their_fields_and_a_union_its_fields(read: Rust, workshop: Codebase) -> None:
    shape = type_at(read, "geometry::types::Shape")
    assert [
        (variant.name, [(field.name, field.type.path) for field in variant.fields]) for variant in shape.variants
    ] == [
        ("Empty", []),
        ("Circle", [("0", "u32")]),
        ("Rectangle", [("width", "u32"), ("height", "u32")]),
    ]
    assert shape.fields == ()
    assert shape.variants[1].span.start == at(workshop, TYPES, "Circle(u32)")
    assert shape.variants[2].fields[1].span.start == at(workshop, TYPES, "height: u32")
    bits = type_at(read, "geometry::types::Bits")
    assert [(field.name, field.type.path) for field in bits.fields] == [("whole", "u32"), ("parts", "[u8; 4]")]


def test_a_type_parameter_has_the_traits_demanded_of_it_wherever_they_are_written(read: Rust) -> None:
    holder = type_at(read, "geometry::types::Holder")
    # Neither the lifetime `'a` nor the constant `N` is a type parameter. `Sized` is demanded by default.
    assert [(parameter.name, [bound.path for bound in parameter.bounds]) for parameter in holder.type_parameters] == [
        ("T", ["core::clone::Clone", "core::fmt::Debug", "core::marker::Sized"]),
        ("U", ["core::default::Default", "core::marker::Sized"]),
    ]
    assert type_at(read, "geometry::types::Point").type_parameters == ()


def test_the_type_of_a_field_names_what_it_is_made_of(read: Rust) -> None:
    uses = type_at(read, "geometry::types::Uses")
    point, shape = type_at(read, "geometry::types::Point"), type_at(read, "geometry::types::Shape")
    types = {field.name: field.type for field in uses.fields}
    assert {name: (type.text, type.path) for name, type in types.items()} == {
        "point": ("Point", "geometry::types::Point"),
        "points": ("Vec<Point>", "alloc::vec::Vec<geometry::types::Point, alloc::alloc::Global>"),
        "by_name": ("HashMap<String, Option<Shape>>", BY_NAME),
        "shared": ("&'a Point", "&geometry::types::Point"),
        "changed": ("&'a mut Point", "&mut geometry::types::Point"),
        "raw": ("*const u8", "*const u8"),
        "slice": ("&'a [Pair]", "&[geometry::types::Pair]"),
        "array": ("[u8; 4]", "[u8; 4]"),
        "tuple": ("(Point, u8)", "(geometry::types::Point, u8)"),
        "nothing": ("()", "()"),
        "function": ("fn(u8) -> Point", "fn(u8) -> Point"),
        "object": ("Box<dyn Debug + 'static>", "alloc::boxed::Box<dyn Debug + 'static, alloc::alloc::Global>"),
        "outside": ("Outsider", "outside::Outsider"),
    }
    assert read.definition_of(types["point"]) is point
    assert read.definitions_of(types["by_name"]) == {shape}
    assert read.definition_of(types["points"].arguments[0]) is point
    # A type that no crate of the workspace defines has no definition.
    assert read.definition_of(types["outside"]) is None and read.definition_of(types["points"]) is None
    assert types["changed"].name == "&mut" and types["changed"].contains_mutable_reference
    assert not types["shared"].contains_mutable_reference


def test_the_type_of_a_field_may_be_a_type_parameter(read: Rust) -> None:
    holder = type_at(read, "geometry::types::Holder")
    assert [(field.name, field.type.path) for field in holder.fields] == [
        ("first", "T"),
        ("second", "U"),
        ("borrowed", "&str"),
        ("many", "[u8; N]"),
    ]


def test_a_field_under_a_false_cfg_is_no_field(read: Rust, tested: Rust) -> None:
    path = "geometry::conditions::Conditional"
    assert [field.name for field in type_at(read, path).fields] == ["always"]
    assert [field.name for field in type_at(tested, path).fields] == ["always", "only_in_tests"]


def test_a_type_declared_in_a_body_is_not_read(read: Rust) -> None:
    assert [definition.path for definition in read.types if definition.name == "Local"] == []


BOUND_BEFORE_AND_AFTER = """pub struct Above<T: Shown>(pub T);

pub trait Shown {}

pub struct Below<T: Shown>(pub T);
"""


def test_a_bound_names_a_trait_of_the_workspace_by_the_path_of_the_trait_wherever_it_is_declared(
    tmp_path: Path, rust_analyzer: RustAnalyzer
) -> None:
    binary = BOUND_BEFORE_AND_AFTER + "\nfn main() {}\n"
    test = BOUND_BEFORE_AND_AFTER + "\n#[test]\nfn runs() {}\n"
    code = package(tmp_path, {LIB: BOUND_BEFORE_AND_AFTER, "src/main.rs": binary, "tests/journey.rs": test})
    rust = rust_analyzer.code(code, WITH_TESTS, CodebasePath("Cargo.toml"))
    traits = {trait.path for crate in rust.crates for trait in crate.traits}
    for root in ("app", "app (binary of app)", "journey (test of app)"):
        shown = f"{root}::Shown"
        assert shown in traits
        bounds = {
            name: [bound.path for each in type_at(rust, f"{root}::{name}").type_parameters for bound in each.bounds]
            for name in ("Above", "Below")
        }
        assert bounds == {"Above": [shown, "core::marker::Sized"], "Below": [shown, "core::marker::Sized"]}


def test_a_type_from_one_version_of_a_dependency_is_told_from_the_type_of_the_same_name_from_another(
    tmp_path: Path, rust_analyzer: RustAnalyzer
) -> None:
    def version(number: str) -> dict[str, str]:
        manifest = f'[package]\nname = "dep"\nversion = "{number}"\nedition = "2024"\n'
        return {f"vendor/dep-{number}/Cargo.toml": manifest, f"vendor/dep-{number}/src/lib.rs": "pub struct Thing;\n"}

    dependencies = (
        '\n[dependencies]\nold = { package = "dep", path = "vendor/dep-1.0.0" }\n'
        'new = { package = "dep", path = "vendor/dep-2.0.0" }\nalone = { path = "vendor/alone" }\n'
    )
    files = {
        "Cargo.toml": MANIFEST + dependencies,
        LIB: "pub struct Uses {\n    pub old: old::Thing,\n    pub new: new::Thing,\n    pub alone: alone::Thing,\n}\n",
        "vendor/alone/Cargo.toml": MANIFEST.replace("app", "alone"),
        "vendor/alone/src/lib.rs": "pub struct Thing;\n",
        **version("1.0.0"),
        **version("2.0.0"),
    }
    rust = rust_analyzer.code(workspace(tmp_path, files), DEFAULT, CodebasePath("Cargo.toml"))
    assert [(field.name, field.type.path) for field in type_at(rust, "app::Uses").fields] == [
        ("old", "dep@1.0.0::Thing"),
        ("new", "dep@2.0.0::Thing"),
        ("alone", "alone::Thing"),
    ]
