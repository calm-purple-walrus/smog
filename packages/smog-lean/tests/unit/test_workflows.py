from pathlib import Path
from unittest.mock import create_autospec

import pytest

from smog.domain.codebase import Codebase, Revision
from smog.domain.errors import DomainError
from smog.domain.paths import CodebasePath
from smog.ports import DependencyError
from smog_lean import lean
from smog_lean.domain.lean import Lean
from smog_lean.infrastructure import data
from smog_lean.ports import LeanCode


def test_public_reader_caches_by_codebase_root_and_body_setting(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    reader = create_autospec(LeanCode, instance=True)
    reader.code.side_effect = [Lean(modules=()) for _ in range(4)]
    monkeypatch.setattr(data, "LEAN_FRONTEND", reader)
    head = Codebase(tmp_path)
    base = head.at(Revision("base"), tmp_path / "checkout")

    default = lean(head)
    assert lean(head, ".", bodies=False) is default
    reader.code.assert_called_once_with(head, CodebasePath("."), bodies=False)
    nested = lean(head, "./nested")
    assert lean(head, "nested/") is nested
    with_bodies = lean(head, bodies=True)
    assert lean(head, bodies=True) is with_bodies
    from_base = lean(base)
    assert len({id(model) for model in (default, nested, with_bodies, from_base)}) == 4
    assert reader.code.call_count == 4
    with pytest.raises(DomainError):
        lean(head, "../outside")
    assert reader.code.call_count == 4


def test_failed_read_can_be_retried(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    reader = create_autospec(LeanCode, instance=True)
    model = Lean(modules=())
    failure = DependencyError("Lake could not load the package")
    reader.code.side_effect = [failure, model]
    monkeypatch.setattr(data, "LEAN_FRONTEND", reader)
    codebase = Codebase(tmp_path)
    with pytest.raises(DependencyError) as raised:
        lean(codebase)
    assert raised.value is failure
    assert lean(codebase) is model
    assert lean(codebase) is model
    assert reader.code.call_count == 2
