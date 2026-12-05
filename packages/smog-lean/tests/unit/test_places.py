import pytest

from smog.domain.errors import DomainError
from smog.domain.paths import CodebasePath
from smog_lean.domain.lean import File, Lean
from smog_lean.domain.places import Place, Span

FILE = CodebasePath("Client.lean")
OTHER = CodebasePath("Other.lean")


def test_source_spans_count_characters_and_preserve_line_endings():
    file = File(path=FILE, text="⟪α⟫\r\n  exact /- 🦉 -/ unwrap α\n")
    project = Lean(modules=(), files=(file,))
    ref = Span(Place(FILE, 2, 17), Place(FILE, 2, 23))
    assert project.file(FILE).text_of(ref) == "unwrap"
    assert str(ref) == "Client.lean:2"
    whole = Span(Place(FILE, 1), Place(FILE, 3))
    assert whole.contains(ref) and whole.spans_several_lines
    assert file.text_of(whole) == file.text
    assert file.text_of(Span(whole.end, whole.end)) == ""
    assert file.text_of(Span(Place(FILE, 1), Place(FILE, 1, 4))) == "⟪α⟫"
    assert file.line_texts == ("⟪α⟫", "  exact /- 🦉 -/ unwrap α")
    with pytest.raises(DomainError):
        project.file(OTHER)


def test_rejects_invalid_places_and_spans():
    with pytest.raises(DomainError):
        Place(FILE, 0)
    with pytest.raises(DomainError):
        Place(FILE, 1, 0)
    with pytest.raises(DomainError):
        Span(Place(FILE, 2), Place(FILE, 1))
    with pytest.raises(DomainError):
        Span(Place(FILE, 1), Place(OTHER, 1))
    file = File(path=FILE, text="α")
    for place in (Place(FILE, 1, 3), Place(FILE, 2), Place(OTHER, 1)):
        with pytest.raises(DomainError):
            file.text_of(Span(place, place))
