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

from ..phase2_skin.schema import is_valid_name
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
        """Build the inputs the AST renamer needs.

        Returns (class_renames, method_maps, field_maps, known_fqns):
          * class_renames  {class fqn -> new simple name}
          * method_maps    {class fqn -> {old method -> new}}
          * field_maps     {class fqn -> {old field  -> new}}
          * known_fqns     every top-level class fqn on disk

        Everything is keyed by fully-qualified name: R8 reuses short names like
        `a` in every package, so a simple-name key would rename unrelated classes
        together. Collisions are resolved by dropping the lower-confidence rename
        (the identifier keeps its obfuscated name rather than clashing):
          * two classes in one package given the same new name, or a new name
            equal to an existing class there;
          * two fields, or two methods, of one class given the same new name.
        """
        def consider(table: dict[str, tuple[str, float]], key: str, new: str, conf: float) -> None:
            if key not in table or conf > table[key][1]:
                table[key] = (new, conf)

        class_best: dict[str, tuple[str, float]] = {}
        method_best: dict[str, dict[str, tuple[str, float]]] = {}
        field_best: dict[str, dict[str, tuple[str, float]]] = {}
        for r in renames:
            ident = r.identifier
            # Also guards renames saved before the schema rejected reserved words.
            if r.confidence < self.confidence_threshold or not ident.qualifier or not is_valid_name(r.new_name, ident.kind.value):
                continue
            if ident.kind is IdentifierKind.CLASS:
                consider(class_best, ident.qualifier, r.new_name, r.confidence)
            elif ident.kind is IdentifierKind.METHOD:
                consider(method_best.setdefault(ident.qualifier, {}), ident.name, r.new_name, r.confidence)
            elif ident.kind is IdentifierKind.FIELD:
                consider(field_best.setdefault(ident.qualifier, {}), ident.name, r.new_name, r.confidence)

        from .ast_renamer import file_field_types, file_hierarchy

        known_fqns: set[str] = set()
        sources: dict[str, str] = {}
        for java in Path(src_dir).rglob("*.java"):
            src = java.read_text(encoding="utf-8", errors="replace")
            fqn = _file_fqn(src)
            if fqn:
                known_fqns.add(fqn)
                sources[fqn] = src
        # fqn -> {field -> declared type fqn}, for resolving field chains like this.a.p
        field_types: dict[str, dict[str, str]] = {}
        supers: dict[str, list[str]] = {}
        declared: dict[str, set[tuple[str, int]]] = {}
        privates: dict[str, set[str]] = {}
        for fqn, src in sources.items():
            ft = file_field_types(src, known_fqns)
            if ft:
                field_types[fqn] = ft
            supers[fqn], declared[fqn], privates[fqn] = file_hierarchy(src, known_fqns)

        groups = _override_groups(supers, declared)
        # One name per override group (an interface method and every
        # implementation, a method and its overrides): the most confident
        # proposal among the members. Named separately they diverge, and the
        # code no longer overrides (`does not override abstract method`).
        for group in groups:
            proposals = [method_best[c][n] for c, n in group if n in method_best.get(c, {})]
            if not proposals:
                continue
            chosen = max(proposals, key=lambda nc: nc[1])
            for c, n in group:
                method_best.setdefault(c, {})[n] = chosen

        # Class-name collisions within a package (highest confidence wins).
        taken: dict[str, set[str]] = {}
        for fqn in known_fqns:
            pkg, _, simple = fqn.rpartition(".")
            if fqn not in class_best:
                taken.setdefault(pkg, set()).add(simple)    # names that stay as they are
        class_renames: dict[str, str] = {}
        for fqn, (new, _) in sorted(class_best.items(), key=lambda kv: -kv[1][1]):
            pkg = fqn.rpartition(".")[0]
            if new in taken.setdefault(pkg, set()):
                continue
            taken[pkg].add(new)
            class_renames[fqn] = new

        def dedupe(table: dict[str, dict[str, tuple[str, float]]]) -> dict[str, dict[str, str]]:
            out: dict[str, dict[str, str]] = {}
            for cls, members in table.items():
                used: set[str] = set()
                keep: dict[str, str] = {}
                for old, (new, _) in sorted(members.items(), key=lambda kv: -kv[1][1]):
                    if new in used:
                        continue
                    used.add(new)
                    keep[old] = new
                out[cls] = keep
            return out

        method_maps = dedupe(method_best)
        # A group renamed in only some of its classes (dropped by a collision in
        # one) would break the override again: then the whole group keeps its name.
        for group in groups:
            names = {method_maps.get(c, {}).get(n) for c, n in group}
            if len(names) > 1:
                for c, n in group:
                    method_maps.get(c, {}).pop(n, None)
        return class_renames, method_maps, dedupe(field_best), known_fqns, field_types, supers, privates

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
        class_renames, method_maps, field_maps, known_fqns, field_types, supers, privates = self._project_model(renames, src_dir)
        count = 0
        for java in src_dir.rglob("*.java"):
            rel = java.relative_to(src_dir)
            source = java.read_text(encoding="utf-8", errors="replace")

            # Primary: scope-aware AST rename. Falls back to a flat rewrite only
            # when the file cannot be parsed - and even then names are resolved
            # per file (own package + imports, own members), never globally.
            new_source = rewrite_ast(source, class_renames, method_maps, field_maps, known_fqns, field_types, supers, privates)
            if new_source is None:
                new_source = self.rewrite_source(
                    source, _fallback_map(source, class_renames, method_maps, field_maps, known_fqns))

            # Java requires a public top-level class to live in a file of the
            # same name, so if we renamed it, rename the file too — otherwise
            # the output cannot compile and the re-compilability metric is wrong.
            rel = _retarget_filename(rel, source, class_renames)

            target = dst_dir / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(new_source, encoding="utf-8")
            count += 1
        return count

    def apply_verified(
        self,
        src_dir: Path,
        dst_dir: Path,
        renames: list[Rename],
        classpath: str | None,
        javac_bin: str = "javac",
        max_rounds: int = 4,
        baseline: tuple[list[Path], set[Path]] | None = None,
    ) -> tuple[int, list[Rename]]:
        """``apply``, then use the compiler as a safety net.

        Compiles the original and renamed trees (same classpath). For every file
        that compiled before but not after, the renames of the class it defines
        are rolled back and everything is re-applied; repeat until no file
        regresses or ``max_rounds`` is hit. Catches breakage no static check
        sees, e.g. a new method name colliding with an inherited framework method.
        Returns ``(files_written, dropped_renames)``. ``baseline`` is an optional
        precomputed ``batch_compile(src_dir, ...)`` result to avoid recompiling the
        unchanged original tree on every call.
        """
        import shutil

        from ..validation.compiler import batch_compile, resolve_classpath

        src_dir, dst_dir = Path(src_dir), Path(dst_dir)
        cp = resolve_classpath(classpath)
        files, bad = baseline if baseline is not None else batch_compile(src_dir, cp, javac_bin)
        ok_before = {_file_fqn(f.read_text(encoding="utf-8", errors="replace")) for f in files if f not in bad}

        active = list(renames)
        dropped: list[Rename] = []
        count = 0
        for _ in range(max_rounds):
            if dst_dir.exists():
                shutil.rmtree(dst_dir)
            count = self.apply(src_dir, dst_dir, active)
            after_files, after_bad = batch_compile(dst_dir, cp, javac_bin)
            # Map broken output files back to the ORIGINAL class they came from.
            renamed_to_orig = {self._renamed_fqn(o, active): o for o in ok_before}
            regressed = set()
            for f in after_bad:
                fqn = _file_fqn(f.read_text(encoding="utf-8", errors="replace"))
                orig = renamed_to_orig.get(fqn)
                if orig:
                    regressed.add(orig)
            if not regressed:
                break
            keep = []
            for r in active:
                (dropped if r.identifier.qualifier in regressed else keep).append(r)
            if len(keep) == len(active):
                break                           # nothing left to roll back
            active = keep
        return count, dropped

    @staticmethod
    def _renamed_fqn(orig_fqn: str, renames: list[Rename]) -> str:
        """Where class ``orig_fqn`` ends up after ``renames`` (same package)."""
        for r in renames:
            if r.identifier.kind is IdentifierKind.CLASS and r.identifier.qualifier == orig_fqn:
                pkg = orig_fqn.rpartition(".")[0]
                return f"{pkg}.{r.new_name}" if pkg else r.new_name
        return orig_fqn


def _ident_len_at(text: str, col: int) -> int:
    """Length of the identifier starting at column ``col`` in ``text``."""
    m = re.match(r"[A-Za-z_$][\w$]*", text[col:])
    return len(m.group(0)) if m else 0


_PUBLIC_TYPE_RE = re.compile(
    # JADX writes `public final /* synthetic */ class X`: allow comments among the modifiers.
    r"\bpublic\s+(?:(?:final|abstract|strictfp)\s+|/\*.*?\*/\s*)*(?:class|interface|enum|record)\s+([A-Za-z_$][\w$]*)"
)
_PKG_RE = re.compile(r"^\s*package\s+([\w.]+)\s*;", re.MULTILINE)
_FIRST_TYPE_RE = re.compile(r"\b(?:class|interface|enum|record)\s+([A-Za-z_$][\w$]*)")


def _override_groups(supers: dict[str, list[str]],
                     declared: dict[str, set[tuple[str, int]]]) -> list[list[tuple[str, str]]]:
    """Sets of (class fqn, method name) that override one another: a method and
    the same-name, same-arity method of any app ancestor (superclass or interface,
    transitively). R8 keeps such methods on one name, so they must get one name."""
    parent: dict[tuple[str, str, int], tuple[str, str, int]] = {}

    def find(x):
        parent.setdefault(x, x)
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def ancestors(fqn):
        seen, order, queue = {fqn}, [], list(supers.get(fqn, []))
        while queue:
            a = queue.pop(0)
            if a not in seen:
                seen.add(a)
                order.append(a)
                queue.extend(supers.get(a, []))
        return order

    for cls, methods in declared.items():
        anc = ancestors(cls)
        for name, arity in methods:
            for a in anc:
                if (name, arity) in declared.get(a, set()):
                    parent[find((cls, name, arity))] = find((a, name, arity))
    members: dict[tuple, list[tuple[str, str]]] = {}
    for key in list(parent):
        members.setdefault(find(key), []).append((key[0], key[1]))
    return [sorted(set(m)) for m in members.values() if len(set(m)) > 1]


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


def _retarget_filename(rel: Path, source: str, class_renames: dict[str, str]) -> Path:
    """If ``source``'s public top-level type was renamed, return ``rel`` with the
    filename updated to match; otherwise return ``rel`` unchanged."""
    m = _PUBLIC_TYPE_RE.search(source)
    if m:
        pkg = _PKG_RE.search(source)
        fqn = f"{pkg.group(1)}.{m.group(1)}" if pkg else m.group(1)
        if fqn in class_renames:
            return rel.with_name(class_renames[fqn] + rel.suffix)
    return rel


_IMPORT_RE = re.compile(r"^\s*import\s+([\w.$]+)\s*;", re.MULTILINE)


def _fallback_map(source: str, class_renames, method_maps, field_maps, known_fqns) -> dict[str, str]:
    """Flat name map for a file the AST renamer can't parse, built from what this
    file can actually see: classes in its package or imported by it, and the
    members of the class it defines. Class names take precedence over members."""
    from .ast_renamer import visible_classes

    pkg_m = _PKG_RE.search(source)
    visible = visible_classes(pkg_m.group(1) if pkg_m else "", _IMPORT_RE.findall(source), known_fqns)
    own = _file_fqn(source)
    flat: dict[str, str] = {}
    flat.update(field_maps.get(own, {}))
    flat.update(method_maps.get(own, {}))
    flat.update({s: class_renames[f] for s, f in visible.items() if f in class_renames})
    return flat


def apply_renames(src_dir: Path, dst_dir: Path, renames: list[Rename], confidence_threshold: float = 0.5) -> int:
    return Renamer(confidence_threshold).apply(src_dir, dst_dir, renames)
