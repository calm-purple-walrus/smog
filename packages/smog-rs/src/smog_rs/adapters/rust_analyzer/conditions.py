"""What the configuration options of a crate switch on and off, and the attributes of its code."""

from collections.abc import Callable, Iterator

import rust_analyzer as ra

from smog_rs.adapters.rust_analyzer.loading import Loaded
from smog_rs.domain.attributes import Attribute
from smog_rs.domain.lints import Suppression
from smog_rs.domain.places import Span

_SUPPRESSING = ("allow", "expect")
"""The attributes that switch a lint off."""
_TEST = "test"
"""The configuration option that cargo sets for a build of the tests, and the attribute of a test function."""


class Conditions:
    """The configuration options of one crate, by which rust-analyzer applies `cfg` and `cfg_attr`."""

    def __init__(self, loaded: Loaded, crate: ra.Crate) -> None:
        self._options = crate.cfg(loaded.database)
        self._with_tests = loaded.build_settings.set_test
        self._edition = crate.edition(loaded.database)

    def applied(self, attribute: ra.AstAttr) -> list[ra.AstMeta]:
        """What the attribute says once `cfg_attr` is applied: what it holds, what its `cfg_attr` switches on, or
        nothing."""
        found: list[ra.AstMeta] = []

        def keep(meta: ra.AstMeta, _: ra.AstAttr) -> None:
            found.append(meta)

        ra.expand_cfg_attr([attribute], self._options, keep)
        return found

    def node_attributes(self, node: ra.SyntaxNode, span: Callable[[ra.SyntaxNode], Span]) -> tuple[Attribute, ...]:
        """The attributes with a path, such as `mutants::skip`. A `cfg` is applied, not listed."""
        return tuple(
            Attribute(span=span(attribute.syntax()), path=_as_written(path.syntax()), input=_input(meta))
            for child in node.children()
            if (attribute := ra.AstAttr.cast(child)) is not None
            for meta in self.applied(attribute)
            if (path := _path(meta)) is not None
        )

    def documentation(self, node: ra.SyntaxNode) -> str:
        """Documentation written on syntax without a HIR owner, including separate module inner attributes."""
        parts: list[str] = []
        for child in node.children():
            if (comment := ra.AstDocComment.cast(child)) is not None:
                parts.append(comment.text().removeprefix(" "))
            elif (attribute := ra.AstAttr.cast(child)) is not None:
                for meta in self.applied(attribute):
                    valued = meta.as_KeyValueMeta()
                    if valued is None or (path := valued.path()) is None or _as_written(path.syntax()) != "doc":
                        continue
                    expr = next((value for part in meta.syntax().children() if (value := ra.AstExpr.cast(part))), None)
                    if expr is not None and repr(expr.syntax().kind()) == "LITERAL":
                        for element in expr.syntax().children_with_tokens():
                            token = element.as_Token()
                            if token is not None and (string := ra.AstString.cast(token)) is not None:
                                parts.append(string.value())
        return "\n".join(parts)

    def switched_off(self, attribute: ra.AstAttr, span: Span) -> list[Suppression]:
        """The lints that the attribute switches off, for each `allow` and `expect` that it holds or that its
        `cfg_attr` switches on."""
        found: list[Suppression] = []
        for meta in self.applied(attribute):
            listing = meta.as_TokenTreeMeta()
            path = None if listing is None else listing.path()
            given = None if listing is None else listing.token_tree()
            if path is None or given is None or _as_written(path.syntax()) not in _SUPPRESSING:
                continue
            lints = ra.parse_tt_as_comma_sep_paths(given, self._edition) or []
            if lints:
                found.append(
                    Suppression(
                        span=span,
                        path=_as_written(path.syntax()),
                        input=str(given.syntax().text()),
                        lints=tuple(_as_written(lint.syntax()) for lint in lints),
                    )
                )
        return found

    def is_switched_off(self, node: ra.SyntaxNode) -> bool:
        """Whether a `cfg` of the node is false in this read, so that the compiler does not see the node."""
        return any(
            (not self._with_tests) if asked is None else self._options.check(asked) is False
            for asked in self._asked(node)
        )

    def _asked(self, node: ra.SyntaxNode) -> Iterator[ra.CfgExpr | None]:
        """What each `cfg` of the node asks for, and None for each `test` attribute."""
        for child in node.children():
            attribute = ra.AstAttr.cast(child)
            for meta in () if attribute is None else self.applied(attribute):
                condition, path = meta.as_CfgMeta(), _path(meta)
                predicate = None if condition is None else condition.cfg_predicate()
                if path is not None and _as_written(path.syntax()) == _TEST:
                    yield None
                elif predicate is not None:
                    yield ra.CfgExpr.parse_from_ast(predicate)


def _path(meta: ra.AstMeta) -> ra.AstPath | None:
    """The path an attribute begins with, such as `allow` in `allow(dead_code)`. None for a `cfg`."""
    plain, listing, valued = meta.as_PathMeta(), meta.as_TokenTreeMeta(), meta.as_KeyValueMeta()
    if plain is not None:
        return plain.path()
    if listing is not None:
        return listing.path()
    return None if valued is None else valued.path()


def _as_written(node: ra.SyntaxNode) -> str:
    """The node as it is written, without the space and the comments inside it."""
    tokens = (element.as_Token() for element in node.descendants_with_tokens())
    return "".join(token.text() for token in tokens if token is not None and not token.kind().is_trivia())


def _input(meta: ra.AstMeta) -> str | None:
    listing = meta.as_TokenTreeMeta()
    if listing is not None and (tree := listing.token_tree()) is not None:
        return str(tree.syntax().text())
    if meta.as_KeyValueMeta() is not None:
        return "=" + str(meta.syntax().text()).partition("=")[2]
    return None
