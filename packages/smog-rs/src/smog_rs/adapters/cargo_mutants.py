import json
import tempfile
from pathlib import Path
from typing import cast

from smog.domain.codebase import Codebase
from smog.domain.errors import DomainError
from smog.ports import DependencyError
from smog_rs.adapters.cargo_command import feature_arguments, run, said
from smog_rs.domain.build_settings import BuildSettings
from smog_rs.domain.mutants import Mutants
from smog_rs.domain.rust import Crate
from smog_rs.ports import Mutations

_RESULTS = (0, 2, 3)
"""The exit codes with which cargo-mutants ends a run that has a result: every mutant was caught, the tests
missed one, a test run timed out. Any other code is a failure: 1 for a wrong call, 4 when the code as it is does
not build or its tests fail."""


class CargoMutantsError(DependencyError):
    """cargo-mutants failed or wrote a report that cannot be read."""


class CargoMutants(Mutations):
    """Runs cargo-mutants on a crate, from the manifest in the crate's folder, and reads the counts of the report
    it writes.

    cargo-mutants copies the workspace into a temporary folder of its own and builds and tests there; its report
    goes to a temporary folder of this adapter. Nothing is written into the codebase's folder. Of the build
    settings it takes the features and the environment. It reads the settings that the workspace has for it,
    `.cargo/mutants.toml`, such as the files to leave out."""

    def mutants(self, codebase: Codebase, crate: Crate, build_settings: BuildSettings) -> Mutants:
        manifest = Path(codebase.folder, crate.folder, "Cargo.toml").absolute()
        try:
            with tempfile.TemporaryDirectory(prefix="smog-rs-mutants-") as output:
                result = run(
                    manifest.parent,
                    # Not `cargo mutants`, which an alias of the user's cargo configuration may stand for.
                    "cargo-mutants",
                    "mutants",
                    *("--manifest-path", str(manifest), "--package", crate.name),
                    *("--output", output),
                    *feature_arguments(build_settings),
                    extra_env=build_settings.extra_env,
                    # For cargo-mutants and for the cargo it runs, whose output it prints when a build fails.
                    own_env={"CARGO_TERM_COLOR": "never"},
                )
                if result.returncode not in _RESULTS:
                    # It says what failed, and prints the output of a build or test run that failed.
                    printed = result.stdout.decode(errors="replace").strip()
                    raise CargoMutantsError(
                        f"cargo-mutants failed for {crate.name}, with {manifest}: {said(result)}\n{printed}"
                    )
                report = Path(output, "mutants.out", "outcomes.json")
                if result.returncode == 0 and not report.exists():
                    # It writes no report where it finds nothing to mutate.
                    return Mutants(0, 0)
                counts: object = json.loads(report.read_bytes())
                caught, missed = _count(counts, "caught"), _count(counts, "missed")
                return Mutants(caught + missed, caught)
        except (OSError, ValueError, DomainError) as error:
            raise CargoMutantsError(f"cargo-mutants wrote a report that cannot be read: {error}") from error


def _count(counts: object, name: str) -> int:
    """A count at the top of the report. A mutant that did not build and one whose tests timed out are counted
    on their own, and are among neither the caught nor the missed."""
    count = cast(dict[str, object], counts).get(name) if isinstance(counts, dict) else None
    if isinstance(count, bool) or not isinstance(count, int):
        raise CargoMutantsError(f"cargo-mutants wrote a report that cannot be read: it has no count `{name}`")
    return count
