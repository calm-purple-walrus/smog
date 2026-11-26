import os
from collections.abc import Iterator

import pytest

_OF_THE_MACHINE = ("CARGO_", "CLIPPY_", "RUSTC", "RUSTDOC", "RUSTFLAGS", "RUSTUP_TOOLCHAIN")
"""How the names of the environment variables begin that change what cargo and its tools build and print."""


@pytest.fixture(autouse=True, scope="session")
def no_cargo_configuration_of_the_machine(tmp_path_factory: pytest.TempPathFactory) -> Iterator[None]:
    """Neither the user's cargo configuration nor the environment changes what a test sees, for the cargo that
    the tests run and for the cargo that the adapters run. cargo's home is an empty folder: the workspaces of the
    tests depend on nothing that cargo would download."""
    with pytest.MonkeyPatch.context() as environment:
        for name in os.environ:
            if name.startswith(_OF_THE_MACHINE):
                environment.delenv(name)
        environment.setenv("CARGO_HOME", str(tmp_path_factory.mktemp("cargo-home")))
        yield
