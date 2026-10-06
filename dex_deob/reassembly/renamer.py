"""Apply renames onto Java source.

Renaming must never touch identifiers inside string literals or comments, or the
code may stop compiling (slide 7: renaming is only credited when files still pass
javac). We tokenize with ``javalang`` when available and rewrite only NAME
tokens; otherwise we fall back to a comment/string-aware regex pass.

This is intentionally a global name substitution for the scaffold. Scope-correct
renaming (two unrelated ``a`` fields in different classes) is a planned
refinement tracked in docs/STATUS.md.
"""

from __future__ import annotations

import re
from pathlib import Path

from ..types import IdentifierKind, Rename

try:
    import javalang  # type: ignore
    from javalang.tokenizer import tokenize, Identifier as JLIdentifier  # type: ignore
    _HAVE_JAVALANG = True
except Exception:  # pragma: no cover
    _HAVE_JAVALANG = False


class Renamer:
    def __init__(self, confidence_threshold: float = 0.5) -> None:
        self.confidence_threshold = confidence_threshold

    def _scoped_maps(self, renames: list[Rename]) -> tuple[dict[str, str], dict[str, dict[str, str]]]:
        """Partition renames into a global map and per-class maps.

        * **Class** renames and **non-private member** renames go in the global
          map: class names are referenced project-wide, and a public/protected
          member may be called from other classes, so its name must change
          everywhere at once or those call sites stop compiling.
        * **Private member** renames are keyed by their owning class, because a
          private field/method can only be referenced inside its own class. This
          is what prevents two unrelated private ``a`` fields in different classes
          from colliding on a single global name.

        Within each bucket the highest-confidence proposal wins on a name clash.
        """
        global_best: dict[str, tuple[str, float]] = {}
        per_class_best: dict[str, dict[str, tuple[str, float]]] = {}

        def consider(table: dict[str, tuple[str, float]], old: str, new: str, conf: float) -> None:
            if old not in table or conf > table[old][1]:
                table[old] = (new, conf)

        for r in renames:
            if r.confidence < self.confidence_threshold:
                continue
            ident = r.identifier
            is_private_member = ident.private and ident.kind in (IdentifierKind.METHOD, IdentifierKind.FIELD)
            if is_private_member and ident.qualifier:
                consider(per_class_best.setdefault(ident.qualifier, {}), ident.name, r.new_name, r.confidence)
            else:
                consider(global_best, ident.name, r.new_name, r.confidence)

        global_map = {old: new for old, (new, _) in global_best.items()}
        per_class = {fqn: {old: new for old, (new, _) in d.items()} for fqn, d in per_class_best.items()}
        return global_map, per_class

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
        global_map, per_class = self._scoped_maps(renames)
        count = 0
        for java in src_dir.rglob("*.java"):
            rel = java.relative_to(src_dir)
            source = java.read_text(encoding="utf-8", errors="replace")

            # A file's effective map = global renames, plus the private-member
            # renames of the class this file defines (which win on any clash).
            file_map = dict(global_map)
            fqn = _file_fqn(source)
            if fqn and fqn in per_class:
                class_simple = fqn.rsplit(".", 1)[-1]
                for old, new in per_class[fqn].items():
                    # A flat name map cannot tell a member token from a same-named
                    # type token, so never let a private member named like its own
                    # class hijack the class token. Such members need the AST-based
                    # pass (docs/STATUS.md); skipping leaves them un-renamed, never
                    # corrupted.
                    if old == class_simple:
                        continue
                    file_map[old] = new

            new_source = self.rewrite_source(source, file_map)

            # Java requires a public top-level class to live in a file of the
            # same name, so if we renamed it, rename the file too — otherwise
            # the output cannot compile and the re-compilability metric is wrong.
            rel = _retarget_filename(rel, source, file_map)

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
