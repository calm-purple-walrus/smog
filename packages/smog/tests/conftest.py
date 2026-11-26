import os

import pytest


@pytest.fixture(autouse=True)
def no_git_configuration_of_the_machine(monkeypatch: pytest.MonkeyPatch) -> None:
    """Neither the user's nor the system's git configuration changes what a test sees, for the git that the tests
    run and for the git that the adapters run."""
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", os.devnull)
    monkeypatch.setenv("GIT_CONFIG_SYSTEM", os.devnull)


@pytest.fixture(autouse=True)
def no_github_token(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
