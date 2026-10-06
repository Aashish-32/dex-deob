"""Apply renames onto Java source.

Primary path: a scope-aware AST pass (:mod:`ast_renamer`) that resolves each
identifier token's role, so a class, a field, and a method that R8 named with the
same letter are renamed independently. If a file cannot be parsed (JADX emits
"bad code" it cannot fully reconstruct), we fall back to a flat, comment/string-
aware token rewrite so the run still completes.

Renaming must never touch identifiers inside string literals or comments, or the
code may stop compiling (slide 7: renaming is only credited when files still pass
javac).
"""

from __future__ import annotations

import re
from pathlib import Path

from ..types import IdentifierKind, Rename
from .ast_renamer import rewrite_ast

try:
    import javalang  # type: ignore
    from javalang.tokenizer import tokenize, Identifier as JLIdentifier  # type: ignore
    _HAVE_JAVALANG = True
except Exception:  # pragma: no cover
    _HAVE_JAVALANG = False


class Renamer:
    def __init__(self, confidence_threshold: float = 0.5) -> None:
        self.confidence_threshold = confidence_threshold

    def _project_model(self, renames: list[Rename], src_dir: Path):
        """Build the inputs the AST renamer needs, plus a flat fallback map.

        Returns (class_map, method_maps, field_maps, simple_to_fqn, flat_map):
          * class_map      {old simple class name -> new}
          * method_maps    {class fqn -> {old method -> new}}
          * field_maps     {class fqn -> {old field  -> new}}
          * simple_to_fqn  {simple class name -> fqn} for unambiguous classes
          * flat_map       {old name -> new} used only when a file won't parse

        Highest-confidence proposal wins on any name clash within a bucket.
        """
        class_best: dict[str, tuple[str, float]] = {}
        method_best: dict[str, dict[str, tuple[str, float]]] = {}
        field_best: dict[str, dict[str, tuple[str, float]]] = {}
        flat_best: dict[str, tuple[str, float]] = {}

        def consider(table: dict[str, tuple[str, float]], key: str, new: str, conf: float) -> None:
            if key not in table or conf > table[key][1]:
                table[key] = (new, conf)

        known_fqns: set[str] = set()
        for r in renames:
            if r.confidence < self.confidence_threshold:
                continue
            ident = r.identifier
            consider(flat_best, ident.name, r.new_name, r.confidence)
            if ident.qualifier:
                known_fqns.add(ident.qualifier)
            if ident.kind is IdentifierKind.CLASS:
                consider(class_best, ident.name, r.new_name, r.confidence)
            elif ident.kind is IdentifierKind.METHOD and ident.qualifier:
                consider(method_best.setdefault(ident.qualifier, {}), ident.name, r.new_name, r.confidence)
            elif ident.kind is IdentifierKind.FIELD and ident.qualifier:
                consider(field_best.setdefault(ident.qualifier, {}), ident.name, r.new_name, r.confidence)

        # Add fqns of every class on disk so receiver types resolve even for
        # classes that were not themselves renamed.
        for java in Path(src_dir).rglob("*.java"):
            fqn = _file_fqn(java.read_text(encoding="utf-8", errors="replace"))
            if fqn:
                known_fqns.add(fqn)

        # simple -> fqn, dropping any simple name that maps to more than one class.
        simple_counts: dict[str, set[str]] = {}
        for fqn in known_fqns:
            simple_counts.setdefault(fqn.rsplit(".", 1)[-1], set()).add(fqn)
        simple_to_fqn = {s: next(iter(fqns)) for s, fqns in simple_counts.items() if len(fqns) == 1}

        unwrap = lambda tbl: {k: {o: n for o, (n, _) in d.items()} for k, d in tbl.items()}
        return (
            {o: n for o, (n, _) in class_best.items()},
            unwrap(method_best),
            unwrap(field_best),
            simple_to_fqn,
            {o: n for o, (n, _) in flat_best.items()},
        )

    # ----- single source --------------------------------------------------
    def rewrite_source(self, source: str, mapping: dict[str, str]) -> str:
        if not mapping:
            return source
        if _HAVE_JAVALANG:
            try:
                return self._rewrite_tokens(source, mapping)
            except Exception:
                pass  # tokenizer chokes on JADX "bad code" — fall back
        return self._rewrite_regex(source, mapping)

    def _rewrite_tokens(self, source: str, mapping: dict[str, str]) -> str:
        # javalang's tokenizer discards exact spacing, so we use token positions
        # to splice replacements into the original text instead of re-emitting.
        edits: list[tuple[int, int, str]] = []  # (line, col, new) 1-indexed
        for tok in tokenize(source):
            if isinstance(tok, JLIdentifier) and tok.value in mapping:
                edits.append((tok.position[0], tok.position[1], mapping[tok.value]))
        if not edits:
            return source
        lines = source.splitlines(keepends=True)
        # apply right-to-left per line so earlier columns stay valid.
        # javalang reports 1-indexed columns, so convert to a 0-indexed offset.
        for line, col, new in sorted(edits, key=lambda e: (e[0], e[1]), reverse=True):
            idx = line - 1
            start = col - 1
            if idx >= len(lines) or start < 0:
                continue
            text = lines[idx]
            old_len = _ident_len_at(text, start)
            lines[idx] = text[:start] + new + text[start + old_len:]
        return "".join(lines)

    def _rewrite_regex(self, source: str, mapping: dict[str, str]) -> str:
        # Split into code / string / comment segments and only rewrite code.
        pattern = re.compile(
            r"(//[^\n]*|/\*.*?\*/|\"(?:\\.|[^\"\\])*\"|'(?:\\.|[^'\\])*')",
            re.DOTALL,
        )
        names = re.compile(r"\b(" + "|".join(re.escape(k) for k in mapping) + r")\b")

        def sub_code(code: str) -> str:
            return names.sub(lambda m: mapping[m.group(1)], code)

        out: list[str] = []
        last = 0
        for m in pattern.finditer(source):
            out.append(sub_code(source[last:m.start()]))
            out.append(m.group(0))  # leave strings/comments untouched
            last = m.end()
        out.append(sub_code(source[last:]))
        return "".join(out)

    # ----- whole project --------------------------------------------------
    def apply(self, src_dir: Path, dst_dir: Path, renames: list[Rename]) -> int:
        """Copy ``src_dir`` to ``dst_dir`` with renames applied. Returns the
        number of files written."""
        src_dir, dst_dir = Path(src_dir), Path(dst_dir)
        class_map, method_maps, field_maps, simple_to_fqn, flat_map = self._project_model(renames, src_dir)
        count = 0
        for java in src_dir.rglob("*.java"):
            rel = java.relative_to(src_dir)
            source = java.read_text(encoding="utf-8", errors="replace")

            # Primary: scope-aware AST rename. Falls back to the flat rewrite only
            # when the file cannot be parsed.
            new_source = rewrite_ast(source, class_map, method_maps, field_maps, simple_to_fqn)
            if new_source is None:
                new_source = self.rewrite_source(source, flat_map)

            # Java requires a public top-level class to live in a file of the
            # same name, so if we renamed it, rename the file too — otherwise
            # the output cannot compile and the re-compilability metric is wrong.
            rel = _retarget_filename(rel, source, class_map)

            target = dst_dir / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(new_source, encoding="utf-8")
            count += 1
        return count


def _ident_len_at(text: str, col: int) -> int:
    """Length of the identifier starting at column ``col`` in ``text``."""
    m = re.match(r"[A-Za-z_$][\w$]*", text[col:])
    return len(m.group(0)) if m else 0


_PUBLIC_TYPE_RE = re.compile(
    r"\bpublic\s+(?:final\s+|abstract\s+|strictfp\s+)*(?:class|interface|enum|record)\s+([A-Za-z_$][\w$]*)"
)
_PKG_RE = re.compile(r"^\s*package\s+([\w.]+)\s*;", re.MULTILINE)
_FIRST_TYPE_RE = re.compile(r"\b(?:class|interface|enum|record)\s+([A-Za-z_$][\w$]*)")


def _file_fqn(source: str) -> str:
    """Fully-qualified name of the primary (first) type declared in ``source``.

    Matches the qualifier the slicer assigns to a class's members, so per-class
    private-member maps line up with the file that defines them.
    """
    cls = _FIRST_TYPE_RE.search(source)
    if not cls:
        return ""
    pkg = _PKG_RE.search(source)
    return f"{pkg.group(1)}.{cls.group(1)}" if pkg else cls.group(1)


def _retarget_filename(rel: Path, source: str, mapping: dict[str, str]) -> Path:
    """If ``source``'s public top-level type was renamed, return ``rel`` with the
    filename updated to match; otherwise return ``rel`` unchanged."""
    m = _PUBLIC_TYPE_RE.search(source)
    if m and m.group(1) in mapping:
        return rel.with_name(mapping[m.group(1)] + rel.suffix)
    return rel


def apply_renames(src_dir: Path, dst_dir: Path, renames: list[Rename], confidence_threshold: float = 0.5) -> int:
    return Renamer(confidence_threshold).apply(src_dir, dst_dir, renames)
