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


def rewrite_ast(
    source: str,
    class_map: dict[str, str],          # old simple class name -> new simple name (global)
    method_maps: dict[str, dict[str, str]],  # fqn -> {old method -> new}
    field_maps: dict[str, dict[str, str]],   # fqn -> {old field -> new}
    simple_to_fqn: dict[str, str],      # simple class name -> fqn (unambiguous only)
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

    # Name tokens with positions, and a flag for whether each is a `.member` access.
    name_toks: list[tuple[int, int, str]] = []
    is_dot_preceded: list[bool] = []
    prev_was_dot = False
    for tok in all_tokens:
        if isinstance(tok, JLId):
            name_toks.append((tok.position[0], tok.position[1], tok.value))
            is_dot_preceded.append(prev_was_dot)
        prev_was_dot = isinstance(tok, Separator) and tok.value == "."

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
        ts = var_types.get(qualifier, qualifier)
        if ts in method_maps or ts in field_maps:
            return ts
        return simple_to_fqn.get(ts)

    # --- 2) walk declarations + references, claiming tokens ---
    for path, node in tree:
        T = type(node).__name__
        pos = getattr(node, "position", None)

        # Member declarations and references are ALWAYS claimed — even when the
        # LLM proposed no rename for them — so step 3 never mistakes a member
        # token named like a class (R8 reuses letters across scopes) for a type
        # reference and corrupts it.
        if T in _CLASS_NODES:
            if pos:
                claim(node.name, pos[0], pos[1], class_map.get(node.name))
        elif T == "ConstructorDeclaration":
            if pos:
                claim(node.name, pos[0], pos[1], class_map.get(node.name))
        elif T == "MethodDeclaration":
            mm = method_maps.get(enclosing_fqn(path) or "", {})
            if pos:
                claim(node.name, pos[0], pos[1], mm.get(node.name))
        elif T == "FieldDeclaration":
            fm = field_maps.get(enclosing_fqn(path) or "", {})
            if pos:
                for d in node.declarators:
                    claim(d.name, pos[0], pos[1], fm.get(d.name))
        elif T == "FormalParameter":
            if pos:
                claim(node.name, pos[0], pos[1], None)        # protect param
        elif T == "LocalVariableDeclaration":
            if pos:
                for d in node.declarators:
                    claim(d.name, pos[0], pos[1], None)        # protect local
        elif T == "MethodInvocation":
            if pos and node.qualifier is not None:
                # qualifier "" = implicit this (current class); a name = a receiver
                # whose type we resolve. (None = chained call, left to the dot guard.)
                if node.qualifier == "":
                    mm = method_maps.get(enclosing_fqn(path) or "", {})
                    claim(node.member, pos[0], pos[1], mm.get(node.member))
                else:
                    mm = method_maps.get(resolve(node.qualifier, path) or "", {})
                    if node.member in mm:
                        claim(node.member, pos[0], pos[1], mm[node.member])
        elif T == "MemberReference":
            if pos:
                if node.qualifier is None:                     # this.field (current class)
                    fm = field_maps.get(enclosing_fqn(path) or "", {})
                    claim(node.member, pos[0], pos[1], fm.get(node.member))
                elif node.qualifier == "":                     # bare local
                    claim(node.member, pos[0], pos[1], None)
                else:
                    fm = field_maps.get(resolve(node.qualifier, path) or "", {})
                    if node.member in fm:
                        claim(node.member, pos[0], pos[1], fm[node.member])

    # --- imports/package: rename the class segment of `import pkg.Class;`, then
    # protect ALL tokens on package/import lines from step 3. A package segment
    # can be spelled like a class (R8 names a package `a` and a class `a`), so it
    # must never be class-renamed as if it were a type reference. ---
    fqn_to_new = {simple_to_fqn[s]: n for s, n in class_map.items() if s in simple_to_fqn}
    protected_lines: set[int] = set()
    if tree.package and tree.package.position:
        protected_lines.add(tree.package.position[0])
    for imp in (tree.imports or []):
        if not imp.position:
            continue
        protected_lines.add(imp.position[0])
        new_simple = fqn_to_new.get(imp.path)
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
        if i in claimed or is_dot_preceded[i]:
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
