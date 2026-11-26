from pathlib import PurePath

from smog.domain.codebase import Codebase
from smog.domain.targets import File


def codebase(folder: str = "/code") -> Codebase:
    return Codebase(PurePath(folder))


def lines(codebase: Codebase, file: File) -> int:
    return file.lines


def text(codebase: Codebase, file: File) -> str:
    return file.text


def score(codebase: Codebase) -> float:
    return 0.5
