import json
from pathlib import Path

import pytest

from smog.domain.codebase import Codebase
from smog.domain.paths import CodebasePath
from smog.ports import DependencyError
from smog_rs.adapters.tree_sitter_toml import ManifestError, TreeSitterToml
from smog_rs.domain.lints import Level, LintLevel
from smog_rs.domain.places import Place
from tests.test_support.workspaces import MANIFEST, content, folder_codebase, tools, write

ALLOW, WARN, DENY, FORBID = Level.ALLOW, Level.WARN, Level.DENY, Level.FORBID


def levels(codebase: Codebase, manifest: str = "Cargo.toml") -> list[LintLevel]:
    return list(TreeSitterToml().lint_levels(codebase, CodebasePath(manifest)).levels)


def level(line: int, column: int, lint: str, level: Level, file: str = "Cargo.toml") -> LintLevel:
    return LintLevel(Place(CodebasePath(file), line, column), lint, level)


def package(folder: Path, lints: str) -> Codebase:
    """The codebase that is `folder`, with the package `app` whose manifest begins with `lints`."""
    write(folder, {"Cargo.toml": f"{lints}\n{MANIFEST}", "src/lib.rs": ""})
    return folder_codebase(folder)


@pytest.mark.parametrize(
    ("lints", "found"),
    [
        ('[lints.rust]\nunsafe_code = "forbid"\n', [level(2, 15, "unsafe_code", FORBID)]),
        ('[lints.clippy]\nunwrap_used = "deny"\n', [level(2, 15, "clippy::unwrap_used", DENY)]),
        ('[lints.rustdoc]\nbare_urls = "warn"\n', [level(2, 13, "rustdoc::bare_urls", WARN)]),
        ('[lints.rust]\nunsafe_code = "allow" # For now.\n', [level(2, 15, "unsafe_code", ALLOW)]),
        ('[lints.rust]\nunsafe_code = { level = "deny", priority = 1 }\n', [level(2, 25, "unsafe_code", DENY)]),
        ('[lints.rust]\nunsafe_code = { priority = 1, level = "deny" }\n', [level(2, 39, "unsafe_code", DENY)]),
        ('[lints.rust.unsafe_code]\npriority = 1\nlevel = "warn"\n', [level(3, 9, "unsafe_code", WARN)]),
        ('lints.rust.unsafe_code = "allow"\n', [level(1, 26, "unsafe_code", ALLOW)]),
        ("[lints]\nclippy.unwrap_used.level = 'allow'\n", [level(2, 28, "clippy::unwrap_used", ALLOW)]),
        (
            '[lints]\nrust = { unsafe_code = "deny", dead_code = { level = "warn" } }\n',
            [level(2, 24, "unsafe_code", DENY), level(2, 54, "dead_code", WARN)],
        ),
        ('lints = { clippy = { unwrap_used = "deny" } }\n', [level(1, 36, "clippy::unwrap_used", DENY)]),
        ('["lints".\'rust\']\n"un\\u0073afe_code" = """deny"""\n', [level(2, 22, "unsafe_code", DENY)]),
        ('[lints.rust]\nunsafe-code = "forbid"\n', [level(2, 15, "unsafe_code", FORBID)]),
        ('[lints.clippy]\n"größe😀" = "warn"\n', [level(2, 12, "clippy::größe😀", WARN)]),
        (
            '[lints.rust]\nunexpected_cfgs = { level = "warn", check-cfg = ["cfg(special)"] }\n',
            [level(2, 29, "unexpected_cfgs", WARN)],
        ),
    ],
)
def test_a_level_is_read_however_the_manifest_writes_it(tmp_path: Path, lints: str, found: list[LintLevel]) -> None:
    assert levels(package(tmp_path, lints)) == found


def test_the_levels_of_a_manifest_are_in_the_order_they_are_written(tmp_path: Path) -> None:
    lints = '[lints.rust]\ndead_code = "warn"\n\n[lints.clippy]\nunwrap_used = "deny"\n\n[lints.rust.unsafe_code]\nlevel = "forbid"\n'
    assert levels(package(tmp_path, lints)) == [
        level(2, 13, "dead_code", WARN),
        level(5, 15, "clippy::unwrap_used", DENY),
        level(8, 9, "unsafe_code", FORBID),
    ]


def test_what_is_no_level_of_a_lint_is_left_out(tmp_path: Path) -> None:
    other = (
        '\n[package.metadata.lints.rust]\nunsafe_code = "allow"\n'
        '\n[package.metadata]\nlisted = [{ lints = { rust = { unsafe_code = "allow" } } }]\n'
        '\n[[bin]]\nname = "app"\npath = "src/lib.rs"\n'
    )
    write(tmp_path, {"Cargo.toml": MANIFEST + other, "src/lib.rs": "fn main() {}\n"})
    assert levels(folder_codebase(tmp_path)) == []


WORKSPACE = {
    "Cargo.toml": (
        '[workspace]\nresolver = "3"\nmembers = ["crates/*"]\nexclude = ["crates/left_out"]\n'
        '\n[workspace.lints.clippy]\nunwrap_used = "deny"\n\n[workspace.lints.rust]\nunsafe_code = { level = "forbid" }\n'
    ),
    "crates/b/Cargo.toml": MANIFEST.replace("app", "b") + '\n[lints.rust]\ndead_code = "allow"\n',
    "crates/b/src/lib.rs": "",
    "crates/a/Cargo.toml": (
        MANIFEST.replace("app", "a")
        + '\n[lints]\nworkspace = true\n\n[dependencies]\nby_path = { path = "../../by_path" }\n'
    ),
    "crates/a/src/lib.rs": "",
    "by_path/Cargo.toml": MANIFEST.replace("app", "by_path") + '\n[lints.rust]\ndead_code = "warn"\n',
    "by_path/src/lib.rs": "",
    "crates/left_out/Cargo.toml": MANIFEST.replace("app", "left_out") + '\n[lints.rust]\ndead_code = "deny"\n',
    "crates/left_out/src/lib.rs": "",
}
IN_THE_WORKSPACE = [
    level(7, 15, "clippy::unwrap_used", DENY),
    level(10, 25, "unsafe_code", FORBID),
    level(7, 13, "dead_code", WARN, "by_path/Cargo.toml"),
    level(7, 13, "dead_code", ALLOW, "crates/b/Cargo.toml"),
]


def test_the_manifests_of_the_workspace_and_of_each_of_its_members_are_read(tmp_path: Path) -> None:
    write(tmp_path, WORKSPACE)
    assert levels(folder_codebase(tmp_path)) == IN_THE_WORKSPACE
    assert levels(folder_codebase(tmp_path), "crates/a/Cargo.toml") == IN_THE_WORKSPACE


def test_a_manifest_outside_the_codebases_folder_is_left_out(tmp_path: Path) -> None:
    write(tmp_path, WORKSPACE)
    assert levels(folder_codebase(tmp_path / "crates" / "b")) == [level(7, 13, "dead_code", ALLOW)]


def test_reading_leaves_the_codebase_as_it_was(tmp_path: Path) -> None:
    write(tmp_path, WORKSPACE)
    before = content(tmp_path)
    assert levels(folder_codebase(tmp_path))
    assert content(tmp_path) == before


def test_a_manifest_that_cargo_does_not_take_is_an_error_that_says_why_without_colours(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("CARGO_TERM_COLOR", "always")
    with pytest.raises(DependencyError, match="loud") as raised:
        levels(package(tmp_path, '[lints.rust]\nunsafe_code = "loud"\n'))
    assert "\x1b" not in str(raised.value)


def test_a_manifest_that_the_grammar_cannot_read_is_an_error_that_names_the_line(tmp_path: Path) -> None:
    with pytest.raises(ManifestError, match=r"Cargo\.toml.*line 3"):
        levels(
            package(tmp_path, '[lints.rust]\ndead_code = "warn"\nunsafe_code = { level = "deny",\n  priority = 1 }\n')
        )


@pytest.mark.parametrize("manifest", ["Cargo.toml", "missing/Cargo.toml"])
def test_a_missing_manifest_is_an_error(tmp_path: Path, manifest: str) -> None:
    with pytest.raises(DependencyError, match=r"Cargo\.toml|missing"):
        levels(folder_codebase(tmp_path), manifest)


def test_cargo_runs_in_the_folder_of_the_manifest_whose_toolchain_it_is(tmp_path: Path) -> None:
    package(tmp_path / "rust", "")
    write(tmp_path, {"rust/rust-toolchain.toml": '[toolchain]\nchannel = "another-toolchain"\n'})
    with pytest.raises(DependencyError, match="another-toolchain"):
        levels(folder_codebase(tmp_path), "rust/Cargo.toml")


def test_a_missing_cargo_is_an_error(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    code = package(tmp_path / "code", "")
    monkeypatch.setenv("PATH", tools(tmp_path / "tools"))
    with pytest.raises(DependencyError, match="cargo could not run"):
        levels(code)


def described(folder: Path, monkeypatch: pytest.MonkeyPatch, manifest: bytes) -> Codebase:
    """The codebase that is the folder `code` of `folder`, with `manifest`, and a stand-in for cargo that lists
    this manifest as the only one of the workspace, whatever it holds."""
    (folder / "code").mkdir()
    (folder / "code" / "Cargo.toml").write_bytes(manifest)
    metadata: dict[str, object] = {"packages": [], "workspace_root": str(folder / "code")}
    monkeypatch.setenv("PATH", tools(folder / "tools", cargo=f"cat <<'END'\n{json.dumps(metadata)}\nEND"))
    return folder_codebase(folder / "code")


def test_a_manifest_is_read_as_cargo_lists_it(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    code = described(tmp_path, monkeypatch, b'[lints.rust]\nunsafe_code = "deny"\n')
    assert levels(code) == [level(2, 15, "unsafe_code", DENY)]


@pytest.mark.parametrize(
    ("manifest", "problem"),
    [
        (b'[lints.rust]\nunsafe_code = "loud"\n', r'Cargo\.toml:2 sets the lint unsafe_code to "loud"'),
        (b"[lints.rust]\nunsafe_code = { level = 2 }\n", r"Cargo\.toml:2 sets the lint unsafe_code to 2"),
        (b"[lints.rust]\nunsafe_code = [1]\n", r"Cargo\.toml:2 sets the lint unsafe_code to \[1\]"),
        (b'[lints.rust]\nunsafe_code = "\\uD800"\n', "no character"),
        (b'[lints.rust]\n"\\uD800" = "deny"\n', "no character"),
        (b'[lints.rust]\nunsafe_code = "deny" # \xff\n', "could not be read"),
        (b"[lints.rust\n", "line 1"),
    ],
)
def test_a_manifest_that_cannot_be_read_is_an_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, manifest: bytes, problem: str
) -> None:
    with pytest.raises(ManifestError, match=problem):
        levels(described(tmp_path, monkeypatch, manifest))


def test_a_manifest_that_is_gone_is_an_error(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    code = described(tmp_path, monkeypatch, b"")
    (tmp_path / "code" / "Cargo.toml").unlink()
    with pytest.raises(ManifestError, match="could not be read"):
        levels(code)


def test_what_cargo_prints_and_cannot_be_read_is_an_error(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    code = package(tmp_path / "code", "")
    monkeypatch.setenv("PATH", tools(tmp_path / "tools", cargo="echo '{\"packages\": 1}'"))
    with pytest.raises(DependencyError, match="cannot be read"):
        levels(code)


def test_a_cargo_that_fails_is_an_error_that_says_why(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    code = package(tmp_path / "code", "")
    monkeypatch.setenv("PATH", tools(tmp_path / "tools", cargo="echo broken >&2; exit 7"))
    with pytest.raises(DependencyError, match="broken"):
        levels(code)
