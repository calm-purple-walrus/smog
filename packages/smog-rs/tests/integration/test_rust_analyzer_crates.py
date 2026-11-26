"""The crates, modules and files that `RustAnalyzer` reads."""

from smog.domain.paths import CodebasePath
from smog_rs.domain.rust import Rust

CLI, GEOMETRY = "crates/cli", "crates/geometry"


def dependencies(rust: Rust, crate: str) -> dict[str, tuple[bool, bool]]:
    """For each dependency of the crate: whether it is a crate of the workspace, and whether it is for tests."""
    [found] = [each for each in rust.crates if each.name == crate]
    return {each.name: (rust.crate_named_by(each) is not None, each.is_for_tests) for each in found.dependencies}


def roots(rust: Rust, crate: str) -> list[tuple[str, str | None, tuple[str, ...]]]:
    """Each root module of the crate: its path, what cargo builds from it if that is no library, and its files."""
    [found] = [each for each in rust.crates if each.name == crate]
    return [
        (module.path, module.built_as, tuple(map(str, module.file_paths)))
        for module in found.modules
        if module.within is None
    ]


def test_the_crates_are_the_members_of_the_workspace_with_their_folders(read: Rust) -> None:
    assert {crate.name: str(crate.folder) for crate in read.crates} == {
        "checks": "crates/checks",
        "geometry-cli": CLI,
        "geometry": GEOMETRY,
        "macros": "crates/macros",
    }


def test_a_dependency_is_a_crate_of_the_workspace_or_a_name_and_says_whether_only_tests_use_it(read: Rust) -> None:
    # `outside` is a normal and a build dependency, `checks` and `probe` are dev-dependencies.
    assert dependencies(read, "geometry") == {
        "checks": (True, True),
        "macros": (True, False),
        "mutants": (False, False),
        "outside": (False, False),
        "probe": (False, True),
    }
    # `geometry` is a normal dependency and, with another feature, a dev-dependency.
    assert dependencies(read, "geometry-cli") == {"checks": (True, True), "geometry": (True, False)}
    assert dependencies(read, "macros") == {}
    crates = {crate.name: crate for crate in read.crates}
    [used] = [each for each in crates["geometry"].dependencies if each.name == "checks"]
    assert read.crate_named_by(used) is crates["checks"]


def test_a_crate_has_a_root_module_for_what_cargo_build_builds_of_it(read: Rust) -> None:
    assert roots(read, "geometry-cli") == [
        ("geometry_cli", None, (f"{CLI}/src/lib.rs",)),
        ("extra (binary of geometry-cli)", "binary of geometry-cli", (f"{CLI}/src/bin/extra.rs",)),
        ("geometry_cli (binary of geometry-cli)", "binary of geometry-cli", (f"{CLI}/src/main.rs",)),
        ("build_script_build (build script of geometry-cli)", "build script of geometry-cli", (f"{CLI}/build.rs",)),
    ]


def test_with_tests_a_crate_also_has_a_root_module_for_each_test_example_and_benchmark(tested: Rust) -> None:
    assert [(path, built_as) for path, built_as, _ in roots(tested, "geometry-cli")] == [
        ("geometry_cli", None),
        ("extra (binary of geometry-cli)", "binary of geometry-cli"),
        ("geometry_cli (binary of geometry-cli)", "binary of geometry-cli"),
        ("shown (example of geometry-cli)", "example of geometry-cli"),
        ("journey (test of geometry-cli)", "test of geometry-cli"),
        ("speed (benchmark of geometry-cli)", "benchmark of geometry-cli"),
        ("build_script_build (build script of geometry-cli)", "build script of geometry-cli"),
    ]


def modules(rust: Rust, within: str) -> dict[str, tuple[str, ...]]:
    """The files of each module whose path begins with `within`."""
    return {
        str(module.path): tuple(map(str, module.file_paths))
        for module in rust.modules
        if str(module.path).startswith(within)
    }


def test_a_module_has_its_path_and_the_file_that_holds_its_code(read: Rust) -> None:
    source = f"{GEOMETRY}/src"
    found = modules(read, "geometry::")
    assert found["geometry::types"] == (f"{source}/types.rs",)
    # A module written inside another is in the file of that one.
    assert found["geometry::types::inner"] == (f"{source}/types.rs",)
    assert found["geometry::util"] == (f"{source}/lib.rs",)
    assert found["geometry::util::deep"] == (f"{source}/util/deep.rs",)
    assert found["geometry::spacing::first"] == (f"{source}/spacing/first.rs",)
    # `#[path = "elsewhere/moved.rs"]`
    assert found["geometry::relocated"] == (f"{source}/elsewhere/moved.rs",)
    assert [module.name for module in read.modules if str(module.path) == "geometry::util::deep"] == ["deep"]


def test_a_module_under_a_false_cfg_is_no_module(read: Rust, tested: Rust) -> None:
    for_tests = {"geometry::tests", "geometry::conditions::tests", "geometry::switches::tests"}
    assert for_tests & modules(read, "geometry::").keys() == set()
    assert for_tests <= modules(tested, "geometry::").keys()
    assert modules(tested, "geometry::tests") == {"geometry::tests": (f"{GEOMETRY}/src/tests.rs",)}


def test_the_modules_of_a_binary_are_told_from_those_of_the_library_that_shares_a_file(read: Rust) -> None:
    shared = (f"{CLI}/src/shared.rs",)
    assert modules(read, "geometry_cli::") == {"geometry_cli::shared": shared}
    assert modules(read, "geometry_cli (binary of geometry-cli)::") == {
        "geometry_cli (binary of geometry-cli)::shared": shared
    }
    assert [str(function.path) for function in read.functions if function.place.file == CodebasePath(shared[0])] == [
        "geometry_cli::shared::shared",
        "geometry_cli (binary of geometry-cli)::shared::shared",
    ]


def test_the_files_are_those_of_the_modules_in_the_codebases_folder_each_once(read: Rust, tested: Rust) -> None:
    files = {str(file.path) for file in read.files}
    assert len(files) == len(read.files)
    assert files >= {
        f"{CLI}/src/shared.rs",
        f"{CLI}/build.rs",
        f"{GEOMETRY}/src/lib.rs",
        f"{GEOMETRY}/src/util/deep.rs",
    }
    # A file of a module under a false `cfg`, a file of a target that `cargo build` does not build, and the files
    # of a dependency outside the workspace.
    assert {f"{GEOMETRY}/src/tests.rs", f"{CLI}/tests/journey.rs", "vendor/outside/src/lib.rs"} & files == set()
    with_tests = {str(file.path) for file in tested.files}
    assert {f"{GEOMETRY}/src/tests.rs", f"{CLI}/tests/journey.rs", f"{CLI}/examples/shown.rs"} <= with_tests
    assert "vendor/outside/src/lib.rs" not in with_tests
