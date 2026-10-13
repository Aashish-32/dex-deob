"""AST-driven, scope-aware renaming.

A flat name map cannot tell apart three different things that R8 names with the
same letter — a class `b`, a field `b`, and a method `b()` all coexist in real
output. This module uses javalang's AST to resolve each identifier token's role,
so those three are renamed independently (or left alone) instead of colliding.

Approach — "claim, then class-rename the rest":

1. Parse the file. (On failure the caller falls back to the flat renamer, so JADX
   "bad code" never breaks the run.)
2. Walk the AST and **claim** the exact token behind every declaration, member
   reference, and local/parameter — locating it in the token stream (which has
   precise positions; AST reference nodes do not). Members and this-references
   get their per-class rename; locals/params are claimed only, to protect them.
3. `ReferenceType` nodes (type usages) carry no position in javalang, so after
   the walk every still-unclaimed token whose value is a renamed class name, and
   which is not a `.member` access, is treated as a type reference and renamed.
4. `import pkg.Class;` lines are updated explicitly from the class map.

Receiver types are resolved from locally declared variable/parameter/field types
(e.g. `c cVar = new c(...)` → `cVar : c`), which is enough to keep cross-class
public-member call sites consistent in JADX output.
"""

from __future__ import annotations

import re

try:
    import javalang  # type: ignore
    from javalang.tokenizer import tokenize, Identifier as JLId, Separator  # type: ignore
    _HAVE_JAVALANG = True
except Exception:  # pragma: no cover
    _HAVE_JAVALANG = False

_CLASS_NODES = {"ClassDeclaration", "InterfaceDeclaration", "EnumDeclaration", "RecordDeclaration"}
_IDENT_RE = re.compile(r"[A-Za-z_$][\w$]*")


def visible_classes(package: str, imports: list[str], known_fqns: set[str]) -> dict[str, str]:
    """Simple name -> fqn for the classes a file can refer to by simple name:
    its single-type imports, then the classes of its own package (Java's rules,
    minus wildcard imports and nested types). R8 reuses short names like `a` in
    every package, so a simple name must be resolved per file, never globally."""
    visible: dict[str, str] = {}
    for fqn in known_fqns:
        pkg, _, simple = fqn.rpartition(".")
        if pkg == package:
            visible[simple] = fqn
    for imp in imports:
        if imp in known_fqns:                      # explicit import shadows same-package
            visible[imp.rsplit(".", 1)[-1]] = imp
    return visible



def file_field_types(source: str, known_fqns: set[str]) -> dict[str, str]:
    """For the primary class in `source`, map each field name to the fqn of its
    declared type, resolved through the file's package and imports. Only app
    types (in `known_fqns`) are kept. Used to follow field chains when renaming."""
    if not _HAVE_JAVALANG:
        return {}
    try:
        tree = javalang.parse.parse(source)
    except Exception:
        return {}
    package = tree.package.name if tree.package else ""
    visible = visible_classes(package, [i.path for i in (tree.imports or []) if not i.wildcard and not i.static],
                              known_fqns)
    out: dict[str, str] = {}
    top = next((t for t in (tree.types or [])), None)
    for member in (getattr(top, "body", None) or []):
        if type(member).__name__ != "FieldDeclaration":
            continue
        tname = getattr(member.type, "name", None)
        owner = (tname if tname in known_fqns else visible.get(tname)) if tname else None
        if owner:
            for d in member.declarators:
                out[d.name] = owner
    return out

def _ref_name(t) -> str | None:
    """Full dotted name of a javalang ReferenceType (`a.b.c` is nested sub_types)."""
    parts = []
    while t is not None and getattr(t, "name", None):
        parts.append(t.name)
        t = getattr(t, "sub_type", None)
    return ".".join(parts) or None


def file_hierarchy(source: str, known_fqns: set[str]) -> tuple[list[str], set[tuple[str, int]], set[str]]:
    """For the primary class in `source`: its direct app supertypes (superclass and
    interfaces that are classes of this app, as fqns), the methods it declares as
    (name, parameter count), and the names of its private fields and methods.
    Used to rename overriding methods as one group, and to resolve inherited
    members the way Java does (a private member isn't visible from other classes)."""
    if not _HAVE_JAVALANG:
        return [], set(), set()
    try:
        tree = javalang.parse.parse(source)
    except Exception:
        return [], set(), set()
    top = next(iter(tree.types or []), None)
    if top is None:
        return [], set(), set()
    package = tree.package.name if tree.package else ""
    visible = visible_classes(package, [i.path for i in (tree.imports or []) if not i.wildcard and not i.static],
                              known_fqns)
    refs = []
    ext = getattr(top, "extends", None)
    refs += ext if isinstance(ext, list) else ([ext] if ext is not None else [])
    refs += getattr(top, "implements", None) or []
    supers = []
    for r in refs:
        name = _ref_name(r)
        fqn = name if name in known_fqns else visible.get(name or "")
        if fqn and fqn not in supers:
            supers.append(fqn)
    methods = {(m.name, len(m.parameters or [])) for m in (getattr(top, "methods", None) or [])}
    private = {m.name for m in (getattr(top, "methods", None) or []) if "private" in (m.modifiers or set())}
    for f in getattr(top, "fields", None) or []:
        if "private" in (f.modifiers or set()):
            private.update(d.name for d in f.declarators)
    return supers, methods, private


def rewrite_ast(
    source: str,
    class_renames: dict[str, str],           # class fqn -> new simple name
    method_maps: dict[str, dict[str, str]],  # class fqn -> {old method -> new}
    field_maps: dict[str, dict[str, str]],   # class fqn -> {old field -> new}
    known_fqns: set[str],                    # every class fqn in the project
    field_types: dict[str, dict[str, str]] | None = None,  # class fqn -> {field -> type fqn}
    supers: dict[str, list[str]] | None = None,  # class fqn -> direct app superclass/interfaces
    privates: dict[str, set[str]] | None = None,  # class fqn -> its private member names
) -> str | None:
    """Return the rewritten source, or None if the file could not be parsed."""
    if not _HAVE_JAVALANG:
        return None
    try:
        tree = javalang.parse.parse(source)
        all_tokens = list(tokenize(source))
    except Exception:
        return None

    package = tree.package.name if tree.package else ""
    visible = visible_classes(package, [i.path for i in (tree.imports or []) if not i.wildcard and not i.static],
                              known_fqns)
    # Simple names this file can see that refer to a renamed class.
    class_map = {s: class_renames[f] for s, f in visible.items() if f in class_renames}

    # Name tokens with positions, a flag for `.member` access, and the dotted
    # qualifier in front of each token (for fully-qualified type references).
    name_toks: list[tuple[int, int, str]] = []
    is_dot_preceded: list[bool] = []
    after_super: list[bool] = []    # `super.member` (javalang gives these no position)
    qualifier_of: list[str] = []
    prev_was_dot = False
    prev_value = None               # value of the token before the previous one's dot
    chain: list[str] = []          # identifiers of the current a.b.c chain so far
    for tok in all_tokens:
        if isinstance(tok, JLId):
            name_toks.append((tok.position[0], tok.position[1], tok.value))
            is_dot_preceded.append(prev_was_dot)
            after_super.append(prev_was_dot and prev_value == "super")
            qualifier_of.append(".".join(chain) if prev_was_dot else "")
            chain = (chain if prev_was_dot else []) + [tok.value]
        elif not (isinstance(tok, Separator) and tok.value == "."):
            chain = []
        is_dot = isinstance(tok, Separator) and tok.value == "."
        if not is_dot:
            prev_value = tok.value
        prev_was_dot = is_dot

    # --- class hierarchy: members inherited from app superclasses/interfaces ---
    supers = supers or {}
    _anc_cache: dict[str, list[str]] = {}

    def ancestors(fqn: str) -> list[str]:
        if fqn not in _anc_cache:
            seen, order, queue = {fqn}, [], list(supers.get(fqn, []))
            while queue:
                s = queue.pop(0)
                if s in seen:
                    continue
                seen.add(s)
                order.append(s)
                queue.extend(supers.get(s, []))
            _anc_cache[fqn] = order
        return _anc_cache[fqn]

    privates = privates or {}

    def lookup(table: dict[str, dict[str, str]], owner: str | None, member: str) -> str | None:
        """A member's rename in `owner` or, when inherited, in its nearest app ancestor.
        As in Java, a private member of a class other than this file's own is
        skipped: R8 reuses a private field's letter for an accessible field in a
        superclass, and from outside `obj.c` means the accessible one."""
        if not owner:
            return None
        for c in [owner, *ancestors(owner)]:
            if c != top_fqn and member in privates.get(c, ()):
                continue
            if member in table.get(c, {}):
                return table[c][member]
            if member in privates.get(c, ()):
                return None          # this file's own private member, not renamed
        return None

    top_fqn = None
    if tree.types:
        top_fqn = f"{package}.{tree.types[0].name}" if package else tree.types[0].name

    claimed: set[int] = set()        # token indices already handled (never class-renamed)
    edits: dict[int, str] = {}       # token index -> new value

    def claim(value: str, line: int, col: int, new: str | None) -> None:
        """Claim the first unclaimed `value` token at or after (line, col)."""
        for i, (l, c, v) in enumerate(name_toks):
            if i in claimed:
                continue
            if v == value and (l, c) >= (line, col):
                claimed.add(i)
                if new is not None and new != value:
                    edits[i] = new
                return

    def claim_member(member: str, qualifier: str, line: int, col: int, new: str | None) -> None:
        """Claim the `.member` token of `qualifier.member`. A qualified access is
        positioned at its qualifier, so in `a.a(x)` (class a, method a) a plain
        claim would take the class token instead of the method."""
        for i, (l, c, v) in enumerate(name_toks):
            if i in claimed or v != member or (l, c) < (line, col):
                continue
            if is_dot_preceded[i] and qualifier_of[i] == qualifier:
                claimed.add(i)
                if new is not None and new != member:
                    edits[i] = new
                return
        claim(member, line, col, new)

    def enclosing_fqn(path) -> str | None:
        cls = None
        for p in path:
            if type(p).__name__ in _CLASS_NODES:
                cls = p
        if cls is None:
            return None
        return f"{package}.{cls.name}" if package else cls.name

    # --- variable -> declared type (simple name), file-wide (good enough for JADX) ---
    var_types: dict[str, str] = {}

    def type_name(t) -> str | None:
        return getattr(t, "name", None)

    for _, node in tree:
        T = type(node).__name__
        if T == "FormalParameter":
            tn = type_name(node.type)
            if tn:
                var_types[node.name] = tn
        elif T in ("LocalVariableDeclaration", "FieldDeclaration"):
            tn = type_name(node.type)
            if tn:
                for d in node.declarators:
                    var_types[d.name] = tn

    def resolve(qualifier: str | None, path) -> str | None:
        """Owning class fqn for a member access with this qualifier."""
        if qualifier is None:
            return None
        if qualifier == "":
            return enclosing_fqn(path)         # implicit this
        if qualifier in known_fqns:
            return qualifier
        if "." in qualifier and field_types:
            # A field chain `x.a.p`: resolve `x`, then follow declared field types.
            head, *rest = qualifier.split(".")
            owner = resolve(head, path)
            for part in rest:
                owner = field_types.get(owner or "", {}).get(part)
                if owner is None:
                    return None
            return owner
        ts = var_types.get(qualifier, qualifier)
        if ts in known_fqns:
            return ts
        return visible.get(ts)          # resolved through this file's package/imports

    def claim_type_named_like(type_node, name: str, pos) -> None:
        """`private final a a;` / `void f(a a)`: R8 often gives a variable the same
        letter as its type. The declaration's position is before the type, so
        claiming the name alone would take the TYPE token, leaving the real name
        token to be class-renamed in step 3. Claim the type token first, as a
        type reference."""
        tn = getattr(type_node, "name", None)
        if tn and tn.rsplit(".", 1)[-1] == name and "." not in tn:
            claim(name, pos[0], pos[1], class_map.get(name))

    _scope_nodes = ("MethodDeclaration", "ConstructorDeclaration", "LambdaExpression")
    _local_cache: dict[int, set[str]] = {}

    def local_names(path) -> set[str]:
        """Names declared as parameters or locals in the enclosing methods and
        lambdas (a lambda also sees its enclosing method's locals)."""
        names: set[str] = set()
        for p in path:
            if type(p).__name__ not in _scope_nodes:
                continue
            if id(p) not in _local_cache:
                found: set[str] = set()
                for _, n in p:
                    t = type(n).__name__
                    if t in ("FormalParameter", "InferredFormalParameter", "CatchClauseParameter",
                             "TryResource") and getattr(n, "name", None):
                        found.add(n.name)
                    elif t in ("LocalVariableDeclaration", "VariableDeclaration"):
                        found.update(d.name for d in n.declarators)
                _local_cache[id(p)] = found
            names |= _local_cache[id(p)]
        return names

    def owner_candidates(path) -> list[str]:
        """Classes whose fields a bare name can mean, innermost first."""
        out = []
        classes = [p for p in path if type(p).__name__ in _CLASS_NODES]
        for depth in range(len(classes), 0, -1):
            chain = "$".join(c.name for c in classes[:depth])
            out.append(f"{package}.{chain}" if package else chain)
        inner = enclosing_fqn(path)
        if inner and inner not in out:
            out.insert(0, inner)
        return out

    # --- 2) walk declarations + references, claiming tokens ---
    handled: set[int] = set()   # reference nodes already resolved as part of a chain
    for path, node in tree:
        T = type(node).__name__
        pos = getattr(node, "position", None)
        if id(node) in handled:
            continue

        if T == "This" and getattr(node, "selectors", None):
            # `this.a.p.foo()`: follow the chain. The first field belongs to the
            # current class; each later member belongs to the declared type of the
            # field before it (decompiled listeners/inner classes reach their
            # activity's fields this way). Once the type is unknown, the remaining
            # selectors are left alone (they are `.member` tokens, so the class
            # pass skips them too).
            owner = enclosing_fqn(path)
            for sel in node.selectors:
                st, spos = type(sel).__name__, getattr(sel, "position", None)
                if st not in ("MemberReference", "MethodInvocation"):
                    break
                handled.add(id(sel))
                if owner is None or not spos:
                    owner = None
                    continue
                if st == "MemberReference":
                    claim(sel.member, spos[0], spos[1], lookup(field_maps, owner, sel.member))
                    owner = (field_types or {}).get(owner, {}).get(sel.member)
                else:
                    claim(sel.member, spos[0], spos[1], lookup(method_maps, owner, sel.member))
                    owner = None      # return types are not tracked
            continue

        # Member declarations and references are ALWAYS claimed — even when the
        # LLM proposed no rename for them — so step 3 never mistakes a member
        # token named like a class (R8 reuses letters across scopes) for a type
        # reference and corrupts it.
        if T in _CLASS_NODES:
            if pos:
                nested = any(type(p).__name__ in _CLASS_NODES for p in path)
                fqn = f"{package}.{node.name}" if package else node.name
                # Only top-level classes are renamed; a nested class named like a
                # top-level class elsewhere in the package must not pick up its name.
                claim(node.name, pos[0], pos[1], None if nested else class_renames.get(fqn))
        elif T == "ConstructorDeclaration":
            if pos:
                claim(node.name, pos[0], pos[1], class_map.get(node.name))
        elif T == "MethodDeclaration":
            mm = method_maps.get(enclosing_fqn(path) or "", {})
            if pos:
                claim_type_named_like(node.return_type, node.name, pos)
                claim(node.name, pos[0], pos[1], mm.get(node.name))
        elif T == "EnumConstantDeclaration":
            # Enum constants are members, like fields. javalang gives them no
            # position, so locate each from its enum's declaration (constants are
            # the first matching tokens after it). Without this claim, a constant
            # named like a renamed class in the same package (R8 reuses `c`, `d`
            # for both) was class-renamed in step 3.
            enum_node = next((p for p in reversed(path) if type(p).__name__ == "EnumDeclaration"), None)
            epos = getattr(enum_node, "position", None)
            if epos:
                fm = field_maps.get(enclosing_fqn(path) or "", {})
                claim(node.name, epos[0], epos[1], fm.get(node.name))
        elif T == "FieldDeclaration":
            fm = field_maps.get(enclosing_fqn(path) or "", {})
            if pos:
                for d in node.declarators:
                    claim_type_named_like(node.type, d.name, pos)
                    claim(d.name, pos[0], pos[1], fm.get(d.name))
        elif T == "FormalParameter":
            if pos:
                claim_type_named_like(node.type, node.name, pos)
                claim(node.name, pos[0], pos[1], None)        # protect param
        elif T == "LocalVariableDeclaration":
            if pos:
                for d in node.declarators:
                    claim_type_named_like(node.type, d.name, pos)
                    claim(d.name, pos[0], pos[1], None)        # protect local
        elif T == "MethodInvocation":
            if pos and node.qualifier is not None:
                # qualifier "" = implicit this (current class); a name = a receiver
                # whose type we resolve. (None = chained call, left to the dot guard.)
                if node.qualifier == "":
                    claim(node.member, pos[0], pos[1], lookup(method_maps, enclosing_fqn(path), node.member))
                else:
                    # Claim the member whenever the receiver's class is known, even
                    # with no rename: an unclaimed `a.a(...)` (class a, method a) was
                    # later read as the class path `a.a` and class-renamed.
                    owner = resolve(node.qualifier, path)
                    if owner:
                        claim_member(node.member, node.qualifier, pos[0], pos[1], lookup(method_maps, owner, node.member))
        elif T == "MemberReference":
            if pos:
                if node.qualifier is None:                     # this.field (current class)
                    claim(node.member, pos[0], pos[1], lookup(field_maps, enclosing_fqn(path), node.member))
                elif node.qualifier == "":
                    # A bare name is a local or parameter when one is declared in
                    # the enclosing method or lambda, else a field of the enclosing
                    # class (Java's scoping rule). JADX writes static fields bare
                    # (`if (c == null) c = new b(ctx)`), so treating every bare
                    # name as a local left these uses unrenamed while their
                    # declaration was renamed.
                    new = None
                    if node.member not in local_names(path):
                        for owner in owner_candidates(path):
                            new = lookup(field_maps, owner, node.member)
                            if new:
                                break
                    claim(node.member, pos[0], pos[1], new)
                else:
                    owner = resolve(node.qualifier, path)
                    if owner:
                        claim_member(node.member, node.qualifier, pos[0], pos[1], lookup(field_maps, owner, node.member))

    # --- imports/package: rename the class segment of `import pkg.Class;`, then
    # protect ALL tokens on package/import lines from step 3. A package segment
    # can be spelled like a class (R8 names a package `a` and a class `a`), so it
    # must never be class-renamed as if it were a type reference. ---
    protected_lines: set[int] = set()
    if tree.package and tree.package.position:
        protected_lines.add(tree.package.position[0])
    for imp in (tree.imports or []):
        if not imp.position:
            continue
        protected_lines.add(imp.position[0])
        new_simple = class_renames.get(imp.path)
        if not new_simple:
            continue
        simple = imp.path.rsplit(".", 1)[-1]
        # the class segment is the LAST matching token on the import line
        best = None
        for i, (l, c, v) in enumerate(name_toks):
            if l == imp.position[0] and v == simple:
                best = i
        if best is not None and new_simple != simple:
            edits[best] = new_simple
    for i, (l, c, v) in enumerate(name_toks):
        if l in protected_lines:
            claimed.add(i)

    # --- 3) remaining type references (ReferenceType has no position) ---
    for i, (l, c, v) in enumerate(name_toks):
        if i in claimed:
            continue
        if after_super[i]:
            # `super.m()` / `super.f`: a member of the class's app superclass chain.
            if top_fqn:
                new = lookup(method_maps, top_fqn, v) or lookup(field_maps, top_fqn, v)
                if new and new != v:
                    edits[i] = new
            continue
        if is_dot_preceded[i]:
            qual = qualifier_of[i]
            # Fully-qualified class reference `com.x.pkg.a`: the dotted prefix is
            # a package and `prefix.v` is a renamed class.
            full = f"{qual}.{v}"
            if qual and full in class_renames and class_renames[full] != v:
                edits[i] = class_renames[full]
                continue
            # Static member through a class path, `com.x.pkg.a.FIELD` or `a.FIELD`
            # (e.g. enum constants in switch maps: `iArr[c.v.c.ordinal()]`). javalang
            # folds these into a method-call qualifier string, so the reference
            # handlers above never see them.
            owner = qual if qual in known_fqns else visible.get(qual)
            if owner:
                new = lookup(field_maps, owner, v) or lookup(method_maps, owner, v)
                if new and new != v:
                    edits[i] = new
            continue
        if v in class_map and class_map[v] != v:
            edits[i] = class_map[v]

    if not edits:
        return source
    return _apply_edits(source, [(name_toks[i][0], name_toks[i][1], new) for i, new in edits.items()])


def _apply_edits(source: str, edits: list[tuple[int, int, str]]) -> str:
    """Splice (line, 1-indexed col, new) edits into source, right-to-left per line."""
    lines = source.splitlines(keepends=True)
    for line, col, new in sorted(edits, key=lambda e: (e[0], e[1]), reverse=True):
        idx, start = line - 1, col - 1
        if idx >= len(lines) or start < 0:
            continue
        text = lines[idx]
        m = _IDENT_RE.match(text[start:])
        old_len = len(m.group(0)) if m else 0
        lines[idx] = text[:start] + new + text[start + old_len:]
    return "".join(lines)
