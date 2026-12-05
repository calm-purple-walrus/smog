from smog_lean.domain.syntax import SyntaxForm, SyntaxNode


def test_descendants_visit_occurrences_in_preorder_including_spanless_nodes():
    missing = SyntaxNode(kind="missing", form=SyntaxForm.MISSING, span=None)
    inner = SyntaxNode(kind="null", form=SyntaxForm.NODE, span=None, children=(missing,))
    root = SyntaxNode(kind="custom", form=SyntaxForm.NODE, span=None, children=(inner, missing))
    assert list(root.descendants()) == [inner, missing, missing]
