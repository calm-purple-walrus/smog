from datetime import UTC, datetime

from smog.domain.history import Commit, CommitId, Signature


def commit_id(number: int) -> CommitId:
    return CommitId(f"{number:040x}")


def commit(number: int, *parents: int, email: str = "ada@example.com") -> Commit:
    signature = Signature("Ada", email, datetime(2026, 1, number, tzinfo=UTC))
    return Commit(commit_id(number), signature, signature, f"commit {number}\n", tuple(map(commit_id, parents)))
