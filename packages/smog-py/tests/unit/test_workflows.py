from pathlib import PurePath

import pytest

from smog.domain.codebase import Codebase, Revision
from smog.domain.paths import CodebasePath
from smog.ports import DependencyError
from smog_py.application.workflows import ReadPython
from smog_py.domain.python import Python
from smog_py.ports import PythonCode

ROOTS = (CodebasePath("src"),)


class Reader(PythonCode):
    def __init__(self) -> None:
        self.calls: list[tuple[Codebase, tuple[CodebasePath, ...]]] = []
        self.error: DependencyError | None = None

    def code(self, codebase: Codebase, source_roots: tuple[CodebasePath, ...]) -> Python:
        self.calls.append((codebase, source_roots))
        if self.error is not None:
            raise self.error
        return Python(modules=())


def test_workflows_share_a_read_for_the_same_roots() -> None:
    codebase = Codebase(PurePath("/code"))
    reader = Reader()
    read = ReadPython(reader)
    first = read(codebase, ROOTS)
    assert read(codebase, ROOTS) is first
    other = Reader()
    assert ReadPython(other)(codebase, (CodebasePath("src"),)) is first
    assert other.calls == []

    expanded = (*ROOTS, CodebasePath("tests"))
    assert read(codebase, expanded) is not first
    assert reader.calls == [(codebase, ROOTS), (codebase, expanded)]


def test_base_and_head_have_separate_reads() -> None:
    repository = Codebase(PurePath("/code"))
    base = repository.at(Revision("base"), PurePath("/base"))
    head = repository.at(Revision("head"), PurePath("/head"))
    reader = Reader()
    read = ReadPython(reader)
    assert read(base, ROOTS) is not read(head, ROOTS)
    assert reader.calls[0][0] is base
    assert reader.calls[1][0] is head


def test_failed_read_propagates_and_can_be_retried() -> None:
    codebase = Codebase(PurePath("/code"))
    reader = Reader()
    read = ReadPython(reader)
    reader.error = DependencyError("cannot read main.py")
    with pytest.raises(DependencyError) as failure:
        read(codebase, ROOTS)
    assert failure.value is reader.error

    reader.error = None
    recovered = read(codebase, ROOTS)
    assert read(codebase, ROOTS) is recovered
    assert len(reader.calls) == 2
