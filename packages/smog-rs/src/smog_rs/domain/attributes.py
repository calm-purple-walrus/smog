from dataclasses import dataclass

from smog_rs.domain.places import Span


@dataclass(frozen=True, kw_only=True)
class Attribute:
    """An attribute of an item, such as `#[derive(Debug)]`, as it reads once `cfg_attr` is applied. Documentation
    comments are not among them."""

    span: Span
    path: str
    """Such as `derive` or `mutants::skip`."""
    input: str | None = None
    """What follows the path, as written, such as `(Debug, Clone)` or `= "a.rs"`. None if nothing follows."""
