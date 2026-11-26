from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import PurePath
from types import MappingProxyType
from typing import Literal

from smog.domain.errors import DomainError


@dataclass(frozen=True)
class BuildSettings:
    """The settings the code is read or built with, as cargo would build it. The defaults are those of
    `cargo build`."""

    set_test: bool = False
    """Whether `cfg(test)` is set for the local crates: those cargo takes from a path, not from a registry or git."""
    features: Literal["all"] | frozenset[str] = frozenset()
    """The features to switch on: all of them, or the ones named."""
    no_default_features: bool = False
    """Whether the `default` feature stays off. Only with named features."""
    target: str | None = None
    """The target tuple, such as `x86_64-unknown-linux-gnu`. Without it, `build.target` from the cargo
    configuration, or else the machine's own."""
    cfg_overrides: frozenset[str] = frozenset()
    """Configuration options to set for every crate, such as `debug_assertions`."""
    extra_env: Mapping[str, str | None] = field(default_factory=dict[str, str | None])
    """Environment variables for cargo and rustc, such as `RUSTFLAGS`. None unsets one."""
    extra_args: tuple[str, ...] = ()
    """Extra arguments for the build-script run (`cargo check`)."""
    sysroot: Literal["discover"] | PurePath = "discover"
    """Where the standard library comes from: `"discover"` asks the toolchain rustup picks for the workspace's
    folder; a path names a toolchain's folder."""

    def __post_init__(self) -> None:
        if self.no_default_features and self.features == "all":
            raise DomainError("the default feature stays off only with named features, not with all features")
        if isinstance(self.cfg_overrides, str):
            raise DomainError(f"cfg_overrides is a set of configuration options, not the text {self.cfg_overrides!r}")
        if isinstance(self.features, str) and self.features != "all":
            raise DomainError(f'features is "all" or a set of features, not the text {self.features!r}')
        if self.features != "all":
            object.__setattr__(self, "features", frozenset(self.features))
        object.__setattr__(self, "cfg_overrides", frozenset(self.cfg_overrides))
        object.__setattr__(self, "extra_env", MappingProxyType(dict(self.extra_env)))

    def __hash__(self) -> int:
        return hash(
            (
                self.set_test,
                self.features,
                self.no_default_features,
                self.target,
                self.cfg_overrides,
                frozenset(self.extra_env.items()),
                self.extra_args,
                self.sysroot,
            )
        )
