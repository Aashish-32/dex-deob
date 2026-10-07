"""tree-sitter backend for Java parsing.

Why it exists alongside javalang: decompiled code is often not valid Java.
JADX keeps Kotlin's mangled names (`Text--4IGK_g`) when we tell it not to rename
anything, and javalang (Java 8 only, strict) rejects the whole file, so we fall
back to regex for it. tree-sitter is error-tolerant — the bad span becomes an
ERROR node and the rest of the file still parses — and it gives exact byte
positions for every node.

On the real TODO app: javalang parses 286/310 decompiled files; tree-sitter
yields a usable tree for all 310 (289 with no error nodes).
"""

from __future__ import annotations

from functools import lru_cache

try:
    import tree_sitter_java as _tsj  # type: ignore
    from tree_sitter import Language, Parser  # type: ignore
    HAVE_TREE_SITTER = True
except Exception:  # pragma: no cover
    HAVE_TREE_SITTER = False

TYPE_DECLS = {"class_declaration", "interface_declaration", "enum_declaration", "record_declaration"}


@lru_cache(maxsize=1)
def _parser():
    if not HAVE_TREE_SITTER:
        raise RuntimeError("tree-sitter not installed: pip install tree-sitter tree-sitter-java")
    return Parser(Language(_tsj.language()))


def parse(source: str):
    """Parse Java source. Returns (tree, source_bytes); slice text with node byte offsets."""
    data = source.encode("utf-8")
    return _parser().parse(data), data


def text(node, data: bytes) -> str:
    return data[node.start_byte:node.end_byte].decode("utf-8", errors="replace")


def _is_private(decl, data: bytes) -> bool:
    for child in decl.children:
        if child.type == "modifiers":
            return any(text(m, data) == "private" for m in child.children)
    return False


def find_type(tree, data: bytes, simple: str):
    """The type declaration named `simple`, searching top level first, then nested."""
    stack = list(tree.root_node.children)
    while stack:
        node = stack.pop(0)
        if node.type in TYPE_DECLS:
            name = node.child_by_field_name("name")
            if name is not None and text(name, data) == simple:
                return node
            body = node.child_by_field_name("body")
            if body is not None:
                stack.extend(body.children)
    return None


def member_identifiers(source: str, simple: str) -> list[tuple[str, str, bool]]:
    """Direct members of type `simple` as (kind, name, is_private), kind in
    {"method", "field"}. Locals, parameters and constructors are excluded by
    construction — they are not direct children of the class body."""
    tree, data = parse(source)
    decl = find_type(tree, data, simple)
    if decl is None:
        return []
    body = decl.child_by_field_name("body")
    out: list[tuple[str, str, bool]] = []
    for member in (body.named_children if body is not None else []):
        if member.type == "method_declaration":
            name = member.child_by_field_name("name")
            if name is not None:
                out.append(("method", text(name, data), _is_private(member, data)))
        elif member.type == "field_declaration":
            private = _is_private(member, data)
            for d in member.children_by_field_name("declarator"):
                name = d.child_by_field_name("name")
                if name is not None:
                    out.append(("field", text(name, data), private))
    return out
