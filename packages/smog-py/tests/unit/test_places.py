import pytest

from smog.domain.errors import DomainError
from smog.domain.paths import CodebasePath
from smog_py.domain.places import Place, Span


def test_span_contains_only_ranges_within_its_file_and_endpoints() -> None:
    file = CodebasePath("app/main.py")
    other = CodebasePath("other.py")
    span = Span(Place(file, 2, 4), Place(file, 3, 2))
    assert str(span) == "app/main.py:2"
    assert span.spans_several_lines
    assert span.contains(Span(Place(file, 3), span.end))
    assert not span.contains(Span(Place(file, 3), Place(file, 3, 3)))
    assert not span.contains(Span(Place(other, 3), Place(other, 3, 2)))


def test_rejects_invalid_places_and_spans() -> None:
    file = CodebasePath("main.py")
    with pytest.raises(DomainError):
        Place(file, 0)
    with pytest.raises(DomainError):
        Place(file, 1, 0)
    with pytest.raises(DomainError):
        Span(Place(file, 2, 3), Place(file, 2))
    with pytest.raises(DomainError):
        Span(Place(file, 1), Place(CodebasePath("other.py"), 2))
