"""Making the `Rust` of a workspace that rust-analyzer loaded.

The models are made from the inside out: the paths of the modules, of the type definitions and of the traits
first, which types and bounds name, then what each module holds, the modules, the crates and the files."""

import logging
import re
from collections import Counter
from collections.abc import Iterator
from dataclasses import dataclass, replace
from typing import TypedDict

import rust_analyzer as ra

from smog.domain.paths import CodebasePath
from smog_rs.adapters.rust_analyzer.conditions import Conditions
from smog_rs.adapters.rust_analyzer.loading import Loaded, RustAnalyzerError
from smog_rs.adapters.rust_analyzer.sources import Sources, Written
from smog_rs.adapters.rust_analyzer.written import BodyReader
from smog_rs.domain.attributes import Attribute
from smog_rs.domain.functions import Parameter, SelfParameter, Test
from smog_rs.domain.lints import Suppression
from smog_rs.domain.places import Place
from smog_rs.domain.rust import (
    AssociatedItem,
    Constant,
    Crate,
    Dependency,
    DependencyKind,
    ExternBlock,
    ExternCrate,
    Field,
    File,
    Function,
    Implementation,
    Item,
    ItemMacro,
    MacroRulesDefinition,
    Module,
    ModuleDeclaration,
    Rust,
    Static,
    Trait,
    TypeAlias,
    TypeDefinition,
    Use,
    Variant,
)
from smog_rs.domain.types import Bound, ConstParameter, GenericParameter, Kind, Type, TypeParameter, Visibility

_IGNORE, _SHOULD_PANIC = "ignore", "should_panic"
_LIBRARY, _BINARY, _BUILD_SCRIPT = "library", "binary", "build script"
_BUILT_BY_CARGO_BUILD = (_LIBRARY, _BINARY, _BUILD_SCRIPT)


@dataclass(frozen=True)
class _InCrate:
    """A crate that rust-analyzer loaded, with what is needed to read its code."""

    crate: ra.Crate
    conditions: Conditions
    shown_for: ra.DisplayTarget


@dataclass(frozen=True)
class _Aliases:
    """The type aliases of an implementation of a trait, such as `type Error = Problem;`."""

    trait: ra.Trait
    written_before: str
    """What rust-analyzer writes before the name of an alias of the implementation, with every argument:
    `<Pair as TryFrom<Vec<u8, Global>>>::` for `impl TryFrom<Vec<u8>> for Pair`."""
    by_name: dict[str, ra.TypeAlias]

    def named_by(self, read: ra.Type, within: _InCrate, database: ra.RootDatabase) -> ra.TypeAlias | None:
        """The alias that the type names: `Self::Error` in `impl TryFrom<&Shape> for Pair` is the type
        `<Pair as TryFrom<&Shape>>::Error`. rust-analyzer says which trait an associated type belongs to, but has
        no call for the type and the arguments it is asked of, so those are compared as rust-analyzer writes
        them."""
        if read.as_associated_type_parent_trait(database) != self.trait:
            return None
        written = str(read.display(database, within.shown_for))
        named = written.removeprefix(self.written_before)
        return self.by_name.get(named) if written.startswith(self.written_before) else None


_LOG = logging.getLogger(__name__)
_SUPPRESSION = re.compile(r"#!?\[\s*(?:allow|expect)\b")

_LITERAL = re.compile(r"""'(?:\\.[^']*|[^\\'])'|"(?:\\.|[^\\"])*\"""")
"""A character or a text, as Rust writes it. A lifetime, such as `'a`, has no second `'`."""


def _arguments_written_in(trait: str) -> list[str]:
    """The arguments of a trait as rust-analyzer writes it: `'a`, `4` and `Vec<(u8, u16)>` of
    `Parse<'a, 4, Vec<(u8, u16)>>`."""
    inside = trait.partition("<")[2].removesuffix(">")
    arguments, depth, at = [""], 0, 0
    while at < len(inside):
        literal = _LITERAL.match(inside, at)
        character = inside[at] if literal is None else literal.group()
        is_an_arrow = character == ">" and inside[at - 1 : at] == "-"
        depth += (character in "<([{") - (character in ")]}") - (character == ">" and not is_an_arrow)
        if character == "," and depth == 0:
            arguments.append("")
        else:
            arguments[-1] += character
        at += len(character)
    return [each.strip() for each in arguments if each.strip()]


def _is_a_lifetime(argument: str) -> bool:
    return argument.startswith("'") and not argument.endswith("'")


def _with_another_text(text: str, before: str, after: str) -> str:
    """`text`, with `after` where it writes `before` and no longer name begins with it."""
    return text if before == after else re.sub(re.escape(before) + r"(?![A-Za-z0-9_])", lambda _: after, text)


@dataclass(frozen=True)
class _ReadModule:
    """A module as rust-analyzer loaded it, with the path it has in the `Rust`."""

    name: str
    within: str | None
    built_as: str | None
    read: ra.Module
    crate: _InCrate
    file: Written | None
    """The file that holds its code. None for code outside the codebase's folder."""
    items: list[ra.SyntaxNode] | None
    """The items it declares, as they are written. None for a module that a macro wrote."""

    @property
    def path(self) -> str:
        if self.within is not None:
            return f"{self.within}::{self.name}"
        return self.name if self.built_as is None else f"{self.name} ({self.built_as})"


class _Parameters(TypedDict):
    type_parameters: tuple[TypeParameter, ...]
    generic_parameters: tuple[GenericParameter, ...]


class Reading:
    """One reading of a loaded workspace into a `Rust`."""

    def __init__(self, loaded: Loaded) -> None:
        self._loaded = loaded
        self._database = loaded.database
        self._code = loaded.code
        self._sources = Sources(loaded)
        self._crates_named = Counter(
            str(name) for crate in ra.Crate.all(loaded.database) if (name := crate.display_name(loaded.database))
        )
        self._function_names: dict[ra.Function, str | None] = {}
        self._definitions: dict[ra.Adt, str] = {}
        """The path of each type definition that a file of the codebase writes."""
        self._traits: dict[ra.Trait, str] = {}
        """The path of each trait that a file of the codebase writes."""
        self._tests_made_of: Counter[ra.SyntaxNode] = Counter()
        """How many tests a macro made of each written function, such as one test for each case."""
        self._files: dict[CodebasePath, tuple[Written, _InCrate]] = {}

    def read(self) -> Rust:
        members = self._members()
        modules = {folder: list(self._root_modules(name, data)) for folder, (name, data) in members.items()}
        for found in (module for of_crate in modules.values() for module in of_crate):
            for declared in found.read.declarations(self._database):
                self._name(found, declared)
        crates = tuple(
            Crate(
                name=name,
                folder=folder,
                crates_inside=tuple(other for other in members if other != folder and other.is_relative_to(folder)),
                dependencies=tuple(self._dependencies(data, members)),
                modules=tuple(self._module(found) for found in modules[folder]),
            )
            for folder, (name, data) in members.items()
        )
        files: list[File] = []
        for file, within in self._files.values():
            files.append(
                self._sources.source_file(file, within.conditions.is_switched_off, self._suppressions(file, within))
            )
            self._warn_of_what_is_not_read(file)
        return Rust(crates=crates, files=tuple(files))

    def _warn_of_what_is_not_read(self, file: Written) -> None:
        """Logs a warning for each function, type, trait and implementation that the file declares inside a block,
        such as the body of a function, and for each `allow` and `expect` inside a macro definition: these are
        not read."""
        for node in file.tree.syntax().descendants():
            if ra.AstMacroRules.can_cast(node.kind()):
                first = file.begins_at(node).line
                written = str(node.text())
                for found in _SUPPRESSION.finditer(written):
                    line = first + written.count("\n", 0, found.start())
                    _LOG.warning("%s:%s: a suppression inside a macro definition is not read", file.path, line)
                continue
            function, definition = ra.AstFn.cast(node), ra.AstAdt.cast(node)
            if function is not None or definition is not None:
                name = function.name() if function is not None else definition and definition.name()
                declared = "something without a name" if name is None else name.text()
            elif ra.AstTrait.cast(node) is not None:
                declared = "a trait"
            elif ra.AstImpl.cast(node) is not None:
                declared = "an implementation"
            else:
                continue
            if any(ra.AstBlockExpr.can_cast(around.kind()) for around in list(node.ancestors())[1:]):
                _LOG.warning("%s: %s is declared inside a block and is not read", file.begins_at(node), declared)

    def _suppressions(self, file: Written, within: _InCrate) -> Iterator[Suppression]:
        """The `allow` and `expect` attributes that the file writes, each at the place of the attribute: also
        one that a `cfg_attr` switches on, and one that a macro call is given and writes."""
        pending = [file.tree.syntax()]
        while pending:
            node = pending.pop()
            if within.conditions.is_switched_off(node):
                continue
            if (attribute := ra.AstAttr.cast(node)) is not None:
                found = self._sources.of(node)
                if found is not None and found[0].path == file.path:
                    yield from within.conditions.switched_off(attribute, file.span(found[1]))
            if (call := ra.AstMacroCall.cast(node)) is not None:
                expanded = self._code.expand_macro_call(call)
                if expanded is not None:
                    pending.append(expanded.value)
            pending.extend(reversed(list(node.children())))

    # ---------------------------------------------------------------- crates and modules

    def _members(self) -> dict[CodebasePath, tuple[str, ra.PackageData]]:
        """The name and cargo's description of each member of the workspace in the codebase's folder, by the
        folder of its manifest."""
        cargo = self._loaded.cargo
        found: dict[CodebasePath, tuple[str, ra.PackageData]] = {}
        for package in cargo.packages():
            data = cargo.index_Package(package)
            folder = self._loaded.workspace.in_codebase(str(data.manifest.parent())) if data.is_member else None
            if folder is not None:
                found[folder] = (data.name, data)
        return found

    def _dependencies(
        self, data: ra.PackageData, members: dict[CodebasePath, tuple[str, ra.PackageData]]
    ) -> Iterator[Dependency]:
        """What the package depends on: each package once, for tests if every use of it is for tests."""
        cargo = self._loaded.cargo
        kinds: dict[str, list[str]] = {}
        names: dict[str, str] = {}
        for dependency in data.dependencies:
            on = cargo.index_Package(dependency.pkg)
            kinds.setdefault(str(on.manifest.parent()), []).append(repr(dependency.kind))
            names[str(on.manifest.parent())] = on.name
        for manifest_folder, used_as in kinds.items():
            folder = self._loaded.workspace.in_codebase(manifest_folder)
            yield Dependency(
                name=names[manifest_folder],
                kinds=frozenset(DependencyKind(kind.lower()) for kind in used_as),
                is_a_crate_of_the_workspace=folder is not None and folder in members,
            )

    def _root_modules(self, crate_name: str, data: ra.PackageData) -> Iterator[_ReadModule]:
        """Every module of what cargo builds of the package with the build settings, each root module followed by
        the modules inside it."""
        cargo = self._loaded.cargo
        loaded: dict[str, list[ra.Crate]] = {}
        for read in ra.Crate.all(self._database):
            root = self._loaded.files.file_path(read.root_file(self._database)).as_path()
            loaded.setdefault("" if root is None else str(root), []).append(read)
        for target in data.targets:
            built = cargo.index_Target(target)
            kind = _cargo_target(built.kind)
            if kind is None or not (self._loaded.build_settings.set_test or kind in _BUILT_BY_CARGO_BUILD):
                continue
            for read in loaded.get(str(built.root), [])[:1]:
                name = read.display_name(self._database)
                if name is None:
                    raise RustAnalyzerError(
                        f"rust-analyzer has no name for what cargo builds as a {kind} of {crate_name}"
                    )
                within = _InCrate(
                    read,
                    Conditions(self._loaded, read),
                    read.to_display_target(self._database),
                )
                built_as = None if kind == _LIBRARY else f"{kind} of {crate_name}"
                yield from self._modules(read.root_module(self._database), str(name), None, built_as, within)

    def _modules(
        self,
        read: ra.Module,
        name: str,
        within: str | None,
        built_as: str | None,
        crate: _InCrate,
    ) -> Iterator[_ReadModule]:
        """The module and its child modules."""
        file, items = self._written_module(read)
        if file is None and read.is_inline(self._database):
            # A macro wrote the module, such as one with a test for each case of a function.
            self._keep_the_tests_made_in(read)
            return
        found = _ReadModule(name, within, built_as, read, crate, file, items)
        if file is not None and not read.is_inline(self._database):
            self._files.setdefault(file.path, (file, crate))
        yield found
        for inside in read.children(self._database):
            inside_name = inside.name(self._database)
            if inside_name is not None:
                yield from self._modules(inside, inside_name.as_str(), found.path, None, crate)

    def _keep_the_tests_made_in(self, read: ra.Module) -> None:
        """Counts, for each written function, the tests that a macro made of it in a module the macro wrote and
        in the modules inside it."""
        for declared in read.declarations(self._database):
            function = declared.as_Function()
            source = None if function is None else self._code.source(function)
            written = None if source is None else self._code.original_ast_node(source.value)
            if function is not None and written is not None and function.is_test(self._database):
                self._tests_made_of[written.syntax()] += 1
        for inside in read.children(self._database):
            self._keep_the_tests_made_in(inside)

    def _module(self, found: _ReadModule) -> Module:
        items: list[Item] = []
        derived: list[Implementation] = []
        original: dict[ra.SyntaxNode, ra.Function | ra.Adt | ra.Trait | ra.Impl] = {}
        for declaration in found.read.declarations(self._database):
            hir = declaration.as_Function() or declaration.as_Adt() or declaration.as_Trait()
            if hir is not None and (source := self._code.source(hir)) is not None:
                written = self._code.original_ast_node(source.value)
                if written is not None:
                    original[written.syntax()] = hir
                elif name := declaration.canonical_path(self._database, found.crate.crate.edition(self._database)):
                    _LOG.warning("%s::%s is written by a macro and is not read", found.path, name.rsplit("::", 1)[-1])
        for implementation in found.read.impl_defs(self._database):
            adt = self._code.impl_generated_from_derive(implementation)
            if adt is not None:
                if implementation.trait_(self._database) is None:
                    # A derive can also generate inherent helper methods.
                    continue
                adt_source = self._code.source(adt)
                written_adt = self._code.original_ast_node(adt_source.value) if adt_source is not None else None
                if written_adt is not None:
                    derived.append(self._implementation(implementation, found, written_adt.syntax(), derived=True))
            elif (impl_source := self._code.source(implementation)) is not None:
                written_impl = self._code.original_ast_node(impl_source.value)
                if written_impl is not None:
                    original[written_impl.syntax()] = implementation
        for node in found.items or ():
            if found.crate.conditions.is_switched_off(node):
                continue
            item = self._item(node, found, found.path, hir=original.get(node))
            if item is not None:
                items.append(item)
        attributes = ()
        documentation = ""
        if found.file is not None:
            inline = self._declaration(found.read) if found.read.is_inline(self._database) else None
            scope = _child(inline.syntax(), "ITEM_LIST") if inline is not None else found.file.tree.syntax()
            if scope is not None:
                attributes = self._attributes(scope, found.crate)
                documentation = found.crate.conditions.documentation(scope)
        return Module(
            name=found.name,
            within=found.within,
            built_as=found.built_as,
            file_paths=() if found.file is None else (found.file.path,),
            attributes=attributes,
            documentation=documentation,
            items=tuple(items),
            derived_implementations=tuple(derived),
        )

    def _attributes(self, node: ra.SyntaxNode, within: _InCrate) -> tuple[Attribute, ...]:
        return within.conditions.node_attributes(node, self._sources.span)

    def _item(
        self,
        node: ra.SyntaxNode,
        module: _ReadModule,
        within: str,
        aliases: _Aliases | None = None,
        *,
        has_visibility: bool = True,
        hir: ra.Function | ra.Adt | ra.Trait | ra.Impl | None = None,
    ) -> Item | None:
        kind = repr(node.kind())
        if (written := ra.AstFn.cast(node)) is not None:
            function = hir if isinstance(hir, ra.Function) else self._code.to_def(written)
            return None if function is None else self._function(within, function, module, aliases, has_visibility)
        if (adt := ra.AstAdt.cast(node)) is not None:
            definition = hir if isinstance(hir, ra.Adt) else self._code.to_def(adt)
            return None if definition is None else self._definition(module, definition, node)
        if (ast_impl := ra.AstImpl.cast(node)) is not None:
            impl = hir if isinstance(hir, ra.Impl) else self._code.to_def(ast_impl)
            return None if impl is None else self._implementation(impl, module, node)
        span = self._sources.span(node)
        attrs = self._attributes(node, module.crate)
        if (ast_trait := ra.AstTrait.cast(node)) is not None:
            trait = hir if isinstance(hir, ra.Trait) else self._code.to_def(ast_trait)
            if trait is None:
                return None
            path = self._path_of_trait(trait)
            return Trait(
                path=path,
                span=span,
                **self._parameters(ra.GenericDef.from_Trait(trait)),
                items=self._associated(node, module, path, None, False, trait.items(self._database)),
                visibility=_visibility(trait.visibility(self._database), module.read),
                attributes=attrs,
                documentation=_docs(trait.hir_docs(self._database)),
            )
        if kind == "USE":
            return Use(
                span=span,
                text=_text_of(node, "USE_TREE"),
                visibility=self._written_visibility(node, module.read),
                attributes=attrs,
                documentation=module.crate.conditions.documentation(node),
            )
        if kind == "EXTERN_CRATE":
            rename = _child(node, "RENAME")
            return ExternCrate(
                span=span,
                name=_text_of(node, "NAME_REF"),
                alias=_text_of(rename, "NAME") or "_" if rename else None,
                visibility=self._written_visibility(node, module.read),
                attributes=attrs,
                documentation=module.crate.conditions.documentation(node),
            )
        if kind == "MODULE":
            return ModuleDeclaration(
                span=span,
                name=_text_of(node, "NAME"),
                is_inline=_child(node, "ITEM_LIST") is not None,
                visibility=self._written_visibility(node, module.read),
                attributes=attrs,
                documentation=module.crate.conditions.documentation(node),
            )
        if kind == "MACRO_RULES":
            return MacroRulesDefinition(
                span=span,
                name=_text_of(node, "NAME"),
                attributes=attrs,
                documentation=module.crate.conditions.documentation(node),
            )
        if kind == "MACRO_CALL":
            return ItemMacro(span=span, path=_text_of(node, "PATH"), attributes=attrs)
        if (external := ra.AstExternBlock.cast(node)) is not None:
            members: list[Function | Static | TypeAlias | ItemMacro] = []
            listed = external.extern_item_list()
            for member in listed.extern_items() if listed else ():
                if not module.crate.conditions.is_switched_off(member.syntax()):
                    item = self._item(member.syntax(), module, within)
                    if isinstance(item, (Function, Static, TypeAlias, ItemMacro)):
                        members.append(item)
            abi = _child(node, "ABI")
            literal = (
                next(
                    (
                        token.text()
                        for part in abi.children_with_tokens()
                        if (token := part.as_Token()) and repr(token.kind()) == "STRING"
                    ),
                    None,
                )
                if abi
                else None
            )
            return ExternBlock(
                span=span,
                abi=literal.strip('"') if literal else None,
                items=tuple(members),
                attributes=attrs,
                documentation=module.crate.conditions.documentation(node),
            )
        if kind in ("CONST", "STATIC", "TYPE_ALIAS"):
            name = _text_of(node, "NAME") or "_"
            if (ast_alias := ra.AstTypeAlias.cast(node)) is not None:
                alias = self._code.to_def(ast_alias)
                has_type = any(ra.AstType.cast(child) for child in node.children())
                declared_type = (
                    self._type(alias.ty(self._database), module.crate, aliases) if has_type and alias else None
                )
                return TypeAlias(
                    span=span,
                    name=name,
                    **self._parameters(ra.GenericDef.from_TypeAlias(alias) if alias else None),
                    type=declared_type,
                    visibility=_visibility(alias.visibility(self._database), module.read)
                    if has_visibility and alias
                    else None,
                    attributes=attrs,
                    documentation=_docs(alias.hir_docs(self._database))
                    if alias
                    else module.crate.conditions.documentation(node),
                )
            written_value = ra.AstConst.cast(node) or ra.AstStatic.cast(node)
            value_def = self._code.to_def(written_value) if written_value is not None else None
            if value_def is None:
                raise RustAnalyzerError(f"{span}: rust-analyzer supplied no declaration for {name}")
            visibility = _visibility(value_def.visibility(self._database), module.read)
            docs = _docs(value_def.hir_docs(self._database))
            declared_type = self._type(value_def.ty(self._database), module.crate, aliases)
            expr = next((expr for child in node.children() if (expr := ra.AstExpr.cast(child))), None)
            value = self._body_reader(module, aliases).expression(expr) if expr else None
            if kind == "STATIC":
                mutable = any(
                    token.text() == "mut" for part in node.children_with_tokens() if (token := part.as_Token())
                )
                return Static(
                    span=span,
                    name=name,
                    type=declared_type,
                    value=value,
                    is_mutable=mutable,
                    visibility=visibility,
                    attributes=attrs,
                    documentation=docs,
                )
            return Constant(
                span=span,
                name=name,
                type=declared_type,
                value=value,
                visibility=visibility if has_visibility else None,
                attributes=attrs,
                documentation=docs,
            )
        _LOG.warning("%s: unsupported Rust item %s", span, kind)
        return None

    def _written_visibility(self, node: ra.SyntaxNode, module: ra.Module) -> Visibility:
        visible = _child(node, "VISIBILITY")
        if visible is None:
            return Visibility.PRIVATE
        restricted = next((path for part in visible.descendants() if (path := ra.AstPath.cast(part))), None)
        if restricted is None:
            return Visibility.PUBLIC
        resolved = self._code.resolve_path(restricted)
        target = resolved.as_Def() if resolved else None
        return Visibility.PRIVATE if target is not None and target.as_Module() == module else Visibility.IN_THE_CRATE

    def _associated(
        self,
        node: ra.SyntaxNode,
        module: _ReadModule,
        within: str,
        aliases: _Aliases | None,
        has_visibility: bool,
        declarations: list[ra.AssocItem],
    ) -> tuple[AssociatedItem, ...]:
        functions: dict[ra.SyntaxNode, ra.Function] = {}
        for declaration in declarations:
            if (function := declaration.as_Function()) is not None:
                source = self._code.source(function)
                written = self._code.original_ast_node(source.value) if source else None
                if written is not None:
                    functions[written.syntax()] = function
        items: list[AssociatedItem] = []
        listed = _child(node, "ASSOC_ITEM_LIST")
        for member in listed.children() if listed is not None else ():
            if repr(member.kind()) in (
                "FN",
                "CONST",
                "TYPE_ALIAS",
                "MACRO_CALL",
            ) and not module.crate.conditions.is_switched_off(member):
                item = self._item(
                    member, module, within, aliases, has_visibility=has_visibility, hir=functions.get(member)
                )
                if isinstance(item, (Function, Constant, TypeAlias, ItemMacro)):
                    items.append(item)
        return tuple(items)

    def _written_module(self, read: ra.Module) -> tuple[Written | None, list[ra.SyntaxNode] | None]:
        """The file that holds the code of the module, and the items it declares, as they are written. No file for
        code outside the codebase's folder, and no items for a module that a macro wrote."""
        if not read.is_inline(self._database):
            holding = read.definition_source(self._database).file_id.file_id()
            file = None if holding is None else self._sources.file(holding)
            return file, None if file is None else [item.syntax() for item in file.tree.items()]
        declared = self._declaration(read)
        found = None if declared is None else self._sources.of(declared.syntax())
        listed = None if declared is None else declared.item_list()
        if found is None or listed is None:
            return None, None
        return found[0], [item.syntax() for item in listed.items()]

    def _declaration(self, read: ra.Module) -> ra.AstModule | None:
        """The `mod` item that declares the module, where a file of the codebase writes it."""
        declared = read.declaration_source(self._database)
        holding = None if declared is None else declared.file_id.file_id()
        if declared is None or holding is None or self._sources.file(holding) is None:
            return None
        return declared.value

    # ---------------------------------------------------------------- type definitions and traits

    def _name(self, module: _ReadModule, declared: ra.ModuleDef) -> None:
        """Keeps the path of a type definition or a trait that the module declares, if a file of the codebase
        writes it."""
        if (function := declared.as_Function()) is not None:
            self._function_names[function] = f"{module.path}::{function.name(self._database).as_str()}"
        definition, trait = declared.as_Adt(), declared.as_Trait()
        if definition is not None and self._place_of_definition(definition) is not None:
            self._definitions[definition] = f"{module.path}::{definition.name(self._database).as_str()}"
        if trait is not None:
            source = self._code.source(trait)
            written = None if source is None else self._code.original_ast_node(source.value)
            if written is not None and self._sources.of(written.syntax()) is not None:
                self._traits[trait] = f"{module.path}::{trait.name(self._database).as_str()}"

    def _place_of_definition(self, read: ra.Adt) -> Place | None:
        """Where the name of the type definition begins, if a file of the codebase writes it."""
        source = self._code.source(read)
        written = None if source is None else self._code.original_ast_node(source.value)
        name = None if written is None else written.name()
        return None if name is None else self._sources.place(name.syntax())

    def _parameters(self, definition: ra.GenericDef | None) -> _Parameters:
        ordered: list[GenericParameter] = []
        parameters = definition.type_or_const_params(self._database) if definition else ()
        for each in parameters:
            if (parameter := each.as_type_param(self._database)) is not None:
                bounds = tuple(Bound(self._path_of_trait(bound)) for bound in parameter.trait_bounds(self._database))
                ordered.append(TypeParameter(parameter.name(self._database).as_str(), bounds))
            else:
                # The bindings expose a const parameter's name through its syntax node.
                source = self._code.source(each)
                if source and (name := _text_of(source.syntax().value, "NAME")):
                    ordered.append(ConstParameter(name.removeprefix("r#")))
        return _Parameters(
            type_parameters=tuple(p for p in ordered if isinstance(p, TypeParameter)),
            # The implicit Self of a trait has no corresponding argument in Implementation.trait_arguments.
            generic_parameters=tuple(p for p in ordered if p.name != "Self"),
        )

    def _definition(self, module: _ReadModule, read: ra.Adt, node: ra.SyntaxNode) -> TypeDefinition | None:
        place = self._place_of_definition(read)
        if place is None:
            return None
        struct, enum, union = read.as_struct(), read.as_enum(), read.as_Union()
        fields = struct.fields(self._database) if struct else union.fields(self._database) if union else []
        return TypeDefinition(
            span=self._sources.span(node),
            place=place,
            name=read.name(self._database).as_str(),
            within=module.path,
            kind=Kind.STRUCT if struct else Kind.ENUM if enum else Kind.UNION,
            **self._parameters(ra.GenericDef.from_Adt(read)),
            fields=tuple(self._fields(fields, module, False)),
            variants=tuple(self._variants(enum, module)) if enum else (),
            visibility=_visibility(read.visibility(self._database), module.read),
            attributes=self._attributes(node, module.crate),
            documentation=_docs(read.hir_docs(self._database)),
        )

    def _variants(self, enum: ra.Enum, module: _ReadModule) -> Iterator[Variant]:
        for variant in enum.variants(self._database):
            source = self._code.source(variant)
            written = self._code.original_ast_node(source.value) if source else None
            if written is None:
                continue
            node = written.syntax()
            expr = next((expr for child in node.children() if (expr := ra.AstExpr.cast(child))), None)
            yield Variant(
                span=self._sources.span(node),
                name=variant.name(self._database).as_str(),
                fields=tuple(self._fields(variant.fields(self._database), module, True)),
                discriminant=self._body_reader(module).expression(expr) if expr else None,
                attributes=self._attributes(node, module.crate),
                documentation=_docs(variant.hir_docs(self._database)),
            )

    def _fields(self, fields: list[ra.Field], module: _ReadModule, in_variant: bool) -> Iterator[Field]:
        for field in fields:
            source = self._code.source(field)
            if source is None:
                continue
            native = source.value.as_Named() or source.value.as_Pos()
            written = self._code.original_ast_node(native) if native else None
            if written is None:
                continue
            node = written.syntax()
            visibility = field.visibility(self._database)
            yield Field(
                span=self._sources.span(node),
                name=field.name(self._database).as_str(),
                type=self._type(field.ty(self._database), module.crate),
                visibility=None if in_variant else _visibility(visibility, module.read),
                attributes=self._attributes(node, module.crate),
                documentation=_docs(field.hir_docs(self._database)),
            )

    def _path_of_trait(self, read: ra.Trait) -> str:
        if read in self._traits:
            return self._traits[read]
        return self._path_outside(ra.ModuleDef.Trait(read), read.module(self._database), read.name(self._database))

    def _path_outside(self, read: ra.ModuleDef, module: ra.Module, name: ra.Name) -> str:
        """The path of something that no file of the codebase writes, from the name of its crate on, such as
        `core::clone::Clone`. Where two crates have one name, as two versions of one dependency do, the version
        follows the name, such as `rand@0.8.5::Rng`."""
        crate = module.krate(self._database)
        shown = crate.display_name(self._database)
        path = read.canonical_path(self._database, crate.edition(self._database)) or name.as_str()
        if shown is None:
            return path
        version = crate.version(self._database) if self._crates_named[str(shown)] > 1 else None
        return f"{shown}::{path}" if version is None else f"{shown}@{version}::{path}"

    # ---------------------------------------------------------------- implementations and functions

    def _with_alias(self, resolved: Type, written: ra.SyntaxNode) -> Type:
        """Only the outer type can name the alias. A nested alias belongs to a different argument."""
        node = _child(written, "PATH")
        path = ra.AstPath.cast(node) if node else None
        resolution = self._code.resolve_path(path) if path else None
        definition = resolution.as_Def() if resolution else None
        if definition and definition.as_TypeAlias():
            return replace(resolved, alias_path=self._canonical_name(definition))
        return resolved

    def _implementation(
        self, read: ra.Impl, module: _ReadModule, node: ra.SyntaxNode, *, derived: bool = False
    ) -> Implementation:
        within = module.crate
        implemented = read.trait_(self._database)
        reference = read.trait_ref(self._database)
        written = None if reference is None else str(reference.display(self._database, within.shown_for))
        span = self._sources.span(node)
        self_type = self._type(read.self_ty(self._database), within)
        arguments = list(self._trait_arguments(reference, written, within)) if reference and written else []
        if not derived:
            # The resolved trait reference has already expanded aliases. Resolve the written paths separately.
            header = [child for child in node.children() if ra.AstType.cast(child)]
            if header:
                self_type = self._with_alias(self_type, header[-1])
            if len(header) == 2:
                for index, argument in enumerate(_written_trait_arguments(header[0])):
                    if index < len(arguments):
                        arguments[index] = self._with_alias(arguments[index], argument)
        implementation = Implementation(
            span=replace(span, from_expansion=True) if derived else span,
            type=self_type,
            **self._parameters(None if derived else ra.GenericDef.from_Impl(read)),
            trait_path=None if implemented is None else self._path_of_trait(implemented),
            trait_arguments=tuple(arguments),
            attributes=() if derived else self._attributes(node, within),
            documentation="" if derived else _docs(read.hir_docs(self._database)),
        )
        if derived:
            return implementation
        aliases = None
        if implemented is not None and written is not None:
            implemented_for = read.self_ty(self._database).display(self._database, within.shown_for)
            aliases = _Aliases(
                implemented,
                f"<{implemented_for} as {written}>::",
                {
                    alias.name(self._database).as_str(): alias
                    for item in read.items(self._database)
                    if (alias := item.as_type_alias())
                },
            )
        return replace(
            implementation,
            items=self._associated(
                node, module, implementation.path, aliases, implemented is None, read.items(self._database)
            ),
        )

    def _trait_arguments(self, reference: ra.TraitRef, written: str, within: _InCrate) -> Iterator[Type]:
        """The type arguments and the const arguments that an implementation gives its trait, in the order
        written. `written` is how rust-analyzer writes the trait with every argument. A const argument is a type
        that names nothing but its text, and a lifetime is no argument."""
        # The first argument of a trait is the type it is implemented for.
        for at, text in enumerate(_arguments_written_in(written), start=1):
            read = reference.get_type_argument(at)
            if read is not None:
                yield self._type(read, within)
            elif not _is_a_lifetime(text):
                yield Type(text, text)

    def _function(
        self,
        within: str,
        read: ra.Function,
        module: _ReadModule,
        aliases: _Aliases | None = None,
        has_visibility: bool = True,
    ) -> Function | None:
        source = self._code.source(read)
        written = self._code.original_ast_node(source.value) if source else None
        name = written.name() if written else None
        place = self._sources.place(name.syntax()) if name else None
        if written is None or name is None or place is None:
            return None
        node = written.syntax()
        reader = self._body_reader(
            module, aliases, under_attribute=source is not None and source.file_id.as_MacroFile() is not None
        )
        attributes = self._attributes(node, module.crate)
        marked = {attribute.path for attribute in attributes}
        tests = (Test(place, _IGNORE in marked, _SHOULD_PANIC in marked),) * (
            read.is_test(self._database) + self._tests_made_of[node]
        )
        parameters: list[Parameter] = []
        self_parameter = None
        signature = iter(read.assoc_fn_params(self._database))
        param_list = _child(node, "PARAM_LIST")
        for param in param_list.children() if param_list else ():
            if repr(param.kind()) not in ("PARAM", "SELF_PARAM") or module.crate.conditions.is_switched_off(param):
                continue
            semantic = next(signature, None)
            if semantic is None:
                continue
            ty = self._type(semantic.ty(), module.crate, aliases)
            if repr(param.kind()) == "SELF_PARAM":
                self_parameter = SelfParameter(span=self._sources.span(param), type=ty)
            else:
                pat = next((pat for child in param.children() if (pat := ra.AstPat.cast(child))), None)
                if pat:
                    parameters.append(Parameter(span=self._sources.span(param), pattern=reader.pattern(pat), type=ty))
        returned = read.async_ret_type(self._database) if read.is_async(self._database) else None
        block = written.body()
        return Function(
            span=self._sources.span(node),
            place=place,
            name=read.name(self._database).as_str(),
            within=within,
            self_parameter=self_parameter,
            parameters=tuple(parameters),
            **self._parameters(ra.GenericDef.from_Function(read)),
            returns=self._returned(returned or read.ret_type(self._database), module.crate, aliases),
            body=reader.block(block) if block else None,
            is_async=read.is_async(self._database),
            visibility=_visibility(read.visibility(self._database), module.read) if has_visibility else None,
            attributes=attributes,
            documentation=_docs(read.hir_docs(self._database)),
            tests=tests,
        )

    def _body_reader(
        self, module: _ReadModule, aliases: _Aliases | None = None, *, under_attribute: bool = False
    ) -> BodyReader:
        def field_owner(field: ra.Field) -> Type:
            declares = field.parent_def(self._database)
            if (struct := declares.as_Struct()) is not None:
                adt = ra.Adt.Struct(struct)
            elif (union := declares.as_Union()) is not None:
                adt = ra.Adt.Union(union)
            elif (variant := declares.as_EnumVariant()) is not None:
                adt = ra.Adt.Enum(variant.parent_enum(self._database))
            else:
                raise RustAnalyzerError("rust-analyzer gave a field without a declaring type")
            return self._type(adt.ty(self._database), module.crate)

        def path_name(path: ra.AstPath) -> str | None:
            resolution = self._code.resolve_path(path)
            definition = resolution.as_Def() if resolution is not None else None
            if definition is not None:
                return self._definition_name(definition, module.crate)
            if resolution is not None and (impl := resolution.as_SelfType()) is not None:
                return self._type(impl.self_ty(self._database), module.crate).name
            return None

        return BodyReader(
            under_attribute=under_attribute,
            code=self._code,
            span=self._sources.span,
            token_span=self._sources.token_span,
            type_of=lambda ty: self._type(ty, module.crate, aliases),
            field_owner=field_owner,
            resolve_path=self._sources.declaration,
            path_name=path_name,
            function_name=lambda f: self._function_name(f, module.crate),
            definition_name=lambda definition: self._definition_name(definition, module.crate),
            attributes=lambda node: self._attributes(node, module.crate),
            active=lambda node: not module.crate.conditions.is_switched_off(node),
        )

    def _function_name(self, function: ra.Function, within: _InCrate) -> str | None:
        if function in self._function_names:
            return self._function_names[function]
        definition = ra.ModuleDef.Function(function)
        path = self._canonical_name(definition)
        source = self._code.source(function)
        parent = source.value.syntax().parent() if source else None
        if parent and repr(parent.kind()) == "ASSOC_ITEM_LIST" and (owner := parent.parent()):
            name = function.name(self._database).as_str()
            if (trait_ast := ra.AstTrait.cast(owner)) is not None and (trait := self._code.to_def(trait_ast)):
                path = f"{self._path_of_trait(trait)}::{name}"
            elif (impl_ast := ra.AstImpl.cast(owner)) is not None and (impl := self._code.to_def(impl_ast)):
                owner_path = self._type(impl.self_ty(self._database), within).path
                ref = impl.trait_ref(self._database)
                trait = impl.trait_(self._database)
                if ref and trait:
                    written = str(ref.display(self._database, within.shown_for))
                    args = ", ".join(arg.path for arg in self._trait_arguments(ref, written, within))
                    owner_path += f" as {self._path_of_trait(trait)}" + (f"<{args}>" if args else "")
                path = f"<{owner_path}>::{name}"
        self._function_names[function] = path
        return path

    def _definition_name(self, definition: ra.ModuleDef, within: _InCrate) -> str | None:
        if (function := definition.as_Function()) is not None:
            return self._function_name(function, within)
        if (adt := definition.as_Adt()) is not None and adt in self._definitions:
            return self._definitions[adt]
        if (trait := definition.as_Trait()) is not None:
            return self._path_of_trait(trait)
        if (variant := definition.as_EnumVariant()) is not None:
            parent = ra.Adt.Enum(variant.parent_enum(self._database))
            path = self._definitions.get(parent) or self._path_of_definition(parent)
            return f"{path}::{variant.name(self._database).as_str()}"
        return self._canonical_name(definition)

    def _canonical_name(self, definition: ra.ModuleDef) -> str | None:
        module = definition.module(self._database)
        if module is None:
            return None
        crate = module.krate(self._database)
        path = definition.canonical_path(self._database, crate.edition(self._database))
        name = crate.display_name(self._database)
        if path is None or name is None:
            return path
        version = crate.version(self._database) if self._crates_named[str(name)] > 1 else None
        return f"{name}::{path}" if version is None else f"{name}@{version}::{path}"

    def _returned(self, read: ra.Type, within: _InCrate, aliases: _Aliases | None) -> Type | None:
        """The type a function returns, or nothing for `()`. Each type alias of the implementation that declares
        the function, such as `Self::Error`, is the type that the implementation sets it to."""
        is_nothing = read.is_tuple() and not read.tuple_fields(self._database)
        return None if is_nothing else self._type(read, within, aliases)

    # ---------------------------------------------------------------- types

    def _type(self, read: ra.Type, within: _InCrate, aliases: _Aliases | None = None) -> Type:
        """The type, with the types it is made of. Its text is how rust-analyzer writes the type for a reader.
        A type that names one of `aliases` is the type the alias stands for."""
        text = self._text(read, within)
        reference, pointer = read.as_reference(), read.as_raw_ptr()
        if reference is not None:
            to, mutability = reference
            text, made_of = self._types(text, [to], within, aliases)
            return Type(text, "&mut" if mutability.is_mut() else "&", made_of)
        if pointer is not None:
            to, mutability = pointer
            text, made_of = self._types(text, [to], within, aliases)
            return Type(text, "*mut" if mutability.is_mut() else "*const", made_of)
        element, array = read.as_slice(), read.as_array(self._database)
        if element is not None:
            return Type(*self._named(text, "[_]", [element], within, aliases))
        if array is not None:
            return Type(*self._named(text, f"[_; {array[1]}]", [array[0]], within, aliases))
        if read.is_tuple():
            return Type(*self._named(text, "()", read.tuple_fields(self._database), within, aliases))
        named, builtin, parameter = read.as_adt(), read.as_builtin(), read.as_type_param(self._database)
        if named is not None:
            name = self._definitions.get(named) or self._path_of_definition(named)
            text, made_of = self._types(text, list(read.type_arguments()), within, aliases)
            return Type(text, name, tuple(self._arguments(read, list(made_of), within)))
        if builtin is not None:
            return Type(text, builtin.name().as_str())
        alias = None if aliases is None else aliases.named_by(read, within, self._database)
        if alias is not None:
            return self._type(alias.ty(self._database), within)
        if parameter is None and read.as_associated_type_parent_trait(self._database) is not None:
            # rust-analyzer visits the associated type itself, then the type it is asked of.
            visited: list[ra.Type] = []
            read.walk(self._database, visited.append)
            if len(visited) > 1 and visited[1].as_type_param(self._database) is None:
                _LOG.warning("the associated type %s stays as written: the type it stands for is not read", text)
        return Type(text, text if parameter is None else parameter.name(self._database).as_str())

    def _named(
        self, text: str, name: str, made_of: list[ra.Type], within: _InCrate, aliases: _Aliases | None
    ) -> tuple[str, str, tuple[Type, ...]]:
        text, types = self._types(text, made_of, within, aliases)
        return text, name, types

    def _types(
        self, text: str, read: list[ra.Type], within: _InCrate, aliases: _Aliases | None
    ) -> tuple[str, tuple[Type, ...]]:
        """The types that a type is made of, and the text of that type. Where one of them names an alias and is
        the type the alias stands for, the text writes that type too."""
        types = tuple(self._type(each, within, aliases) for each in read)
        for before, after in zip(read, types, strict=True):
            text = _with_another_text(text, self._text(before, within), after.text)
        return text, types

    def _text(self, read: ra.Type, within: _InCrate) -> str:
        return str(read.display_truncated(self._database, None, within.shown_for))

    def _arguments(self, read: ra.Type, types: list[Type], within: _InCrate) -> Iterator[Type]:
        """The type arguments and the const arguments of a named type, in the order written. `types` are its
        type arguments as they were read. A const argument, such as the `16` of `Buffer<16>`, is a type that
        names nothing but its text."""
        pending = list(zip(read.type_arguments(), types, strict=True))
        for text in read.type_and_const_arguments(self._database, within.shown_for):
            # rust-analyzer writes each argument as `display` writes a type.
            if pending and str(pending[0][0].display(self._database, within.shown_for)) == text:
                yield pending.pop(0)[1]
            else:
                yield Type(text, text)

    def _path_of_definition(self, read: ra.Adt) -> str:
        return self._path_outside(ra.ModuleDef.Adt(read), read.module(self._database), read.name(self._database))


def _cargo_target(kind: ra.TargetKind) -> str | None:
    """What cargo builds from a root module, as the path of the root module says it."""
    if kind.as_Lib() is not None:
        return _LIBRARY
    kinds = (
        (kind.as_Bin(), _BINARY),
        (kind.as_Example(), "example"),
        (kind.as_Test(), "test"),
        (kind.as_Bench(), "benchmark"),
        (kind.as_BuildScript(), _BUILD_SCRIPT),
    )
    return next((target for is_kind, target in kinds if is_kind), None)


def _written_trait_arguments(trait: ra.SyntaxNode) -> Iterator[ra.SyntaxNode]:
    """Keep the same positions as _trait_arguments, including consts and excluding lifetimes."""
    path = _child(trait, "PATH")
    segment = _child(path, "PATH_SEGMENT") if path else None
    arguments = _child(segment, "GENERIC_ARG_LIST") if segment else None
    if arguments:
        for argument in arguments.children():
            if repr(argument.kind()) in ("TYPE_ARG", "CONST_ARG"):
                yield _child(argument, "PATH_TYPE") or argument


def _child(node: ra.SyntaxNode, kind: str) -> ra.SyntaxNode | None:
    return next((child for child in node.children() if repr(child.kind()) == kind), None)


def _text_of(node: ra.SyntaxNode, kind: str) -> str:
    child = _child(node, kind)
    return str(child.text()) if child is not None else ""


def _visibility(visible: ra.Visibility, module: ra.Module) -> Visibility:
    if visible == ra.Visibility.Public():
        return Visibility.PUBLIC
    return Visibility.PRIVATE if visible.as_Module() == module else Visibility.IN_THE_CRATE


def _docs(docs: ra.Docs | None) -> str:
    return docs.docs() if docs is not None else ""
