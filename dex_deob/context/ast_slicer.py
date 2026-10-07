"""AST slicer and call-graph builder.

Builds a lightweight index of every decompiled class, then, for a target class,
produces a :class:`ContextSlice` containing only:

  * the target class's own source,
  * the signatures of its immediate callers and callees,
  * SDK anchors found anywhere in that neighbourhood,
  * the list of obfuscated identifiers to recover.

``javalang`` is used when importable for accurate structure; otherwise a regex
fallback keeps the slicer usable on partially-decompilable JADX output (which is
common — JADX emits "bad code" blocks it cannot fully reconstruct).
"""

from __future__ import annotations

import re
from pathlib import Path

from ..config import ContextOptions
from ..types import ContextSlice, Identifier, IdentifierKind
from .naming import is_obfuscated_name
from .sdk_anchors import find_sdk_anchors

try:  # structured backend
    import javalang  # type: ignore
    _HAVE_JAVALANG = True
except Exception:  # pragma: no cover - fallback path
    javalang = None  # type: ignore
    _HAVE_JAVALANG = False


_PACKAGE_RE = re.compile(r"^\s*package\s+([\w.]+)\s*;", re.MULTILINE)
_CLASS_DECL_RE = re.compile(r"\b(?:class|interface|enum)\s+([A-Za-z_$][\w$]*)")
_METHOD_SIG_RE = re.compile(
    r"(?:public|private|protected|static|final|abstract|synchronized|native|\s)+"
    r"([\w<>\[\].,\s?]+?)\s+([A-Za-z_$][\w$]*)\s*\(([^)]*)\)\s*(?:throws[\w\s,.]+)?\{",
)
_FIELD_DECL_RE = re.compile(
    r"^\s*(?:public|private|protected|static|final|volatile|transient|\s)+"
    r"([\w<>\[\].,?]+)\s+([A-Za-z_$][\w$]*)\s*[;=]",
    re.MULTILINE,
)


_LEAKY_ANNOTATION_RE = re.compile(
    r"@(?:[\w.]+\.)?(?:DebugMetadata|SourceDebugExtension"
    r"|AggregatedRoot|AggregatedDeps|OriginatingElement|ComponentTreeDeps|ProcessedRootSentinel"
    r"|QualifierMetadata|ScopeMetadata)\s*\("
)
# Compose compiler tracing/source-info calls embed "Original.kt:line" strings.
# Compose's own consumer R8 rules strip these calls in release builds.
_COMPOSE_TRACE_RE = re.compile(
    r"^[ \t]*(?:[\w.]+\.)?ComposerKt\.(?:traceEventStart|sourceInformation\w*)\(.*\);[ \t]*$",
    re.MULTILINE,
)


def strip_name_leaking_annotations(source: str) -> str:
    """Remove annotations that spell out ORIGINAL names but aren't program logic.

    * Kotlin @DebugMetadata / @SourceDebugExtension: coroutine/inline debug info
      that survives R8 and names the original class, method, and source file.
    * Hilt aggregation annotations (@AggregatedRoot, @AggregatedDeps, ...):
      compile-time metadata with full original class names; a normal shrinking
      release build deletes them.

    String literals in real code (e.g. a data class's toString) are left alone —
    they are in every production APK. Scanning to the matching ')' while skipping
    string literals handles the nested arrays and quoted names inside.
    """
    out: list[str] = []
    pos = 0
    for m in _LEAKY_ANNOTATION_RE.finditer(source):
        if m.start() < pos:
            continue
        i, depth, in_str = m.end(), 1, False
        while i < len(source) and depth:
            ch = source[i]
            if in_str:
                if ch == "\\":
                    i += 1
                elif ch == '"':
                    in_str = False
            elif ch == '"':
                in_str = True
            elif ch == "(":
                depth += 1
            elif ch == ")":
                depth -= 1
            i += 1
        out.append(source[pos:m.start()])
        pos = i
    out.append(source[pos:])
    return _COMPOSE_TRACE_RE.sub("", "".join(out))


class ClassInfo:
    """Parsed facts about one decompiled class."""

    def __init__(self, fqn: str, simple: str, path: Path, source: str) -> None:
        self.fqn = fqn
        self.simple = simple
        self.path = path
        self.source = source
        self.method_signatures: list[str] = []
        self.referenced_types: set[str] = set()  # simple names referenced in body


class AstSlicer:
    def __init__(self, options: ContextOptions | None = None) -> None:
        self.opts = options or ContextOptions()
        self.classes: dict[str, ClassInfo] = {}       # fqn -> info
        self._by_simple: dict[str, list[str]] = {}    # simple name -> [fqn, ...]
        self.skipped_large = 0                        # files skipped by size guard

    # ----- indexing -------------------------------------------------------
    def index_dir(self, root: Path) -> "AstSlicer":
        """Parse every ``.java`` file under ``root`` into the class index."""
        root = Path(root)
        limit = self.opts.max_file_bytes
        for java in root.rglob("*.java"):
            try:
                if limit and java.stat().st_size > limit:
                    self.skipped_large += 1
                    continue
                source = java.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            self._index_source(java, source)
        return self

    def _index_source(self, path: Path, source: str) -> None:
        if self.opts.strip_debug_metadata:
            source = strip_name_leaking_annotations(source)
        pkg_m = _PACKAGE_RE.search(source)
        pkg = pkg_m.group(1) if pkg_m else ""
        for simple in self._top_level_classes(source):
            fqn = f"{pkg}.{simple}" if pkg else simple
            info = ClassInfo(fqn, simple, path, source)
            info.method_signatures = self._method_signatures(source)
            info.referenced_types = self._referenced_types(source)
            self.classes[fqn] = info
            self._by_simple.setdefault(simple, []).append(fqn)

    @staticmethod
    def _top_level_classes(source: str) -> list[str]:
        # Good enough for JADX output: one public top-level type per file, but
        # capture all declared types so nested files still resolve.
        return list(dict.fromkeys(_CLASS_DECL_RE.findall(source)))

    @staticmethod
    def _method_signatures(source: str) -> list[str]:
        sigs: list[str] = []
        for ret, name, params in _METHOD_SIG_RE.findall(source):
            ret = " ".join(ret.split())
            params = " ".join(params.split())
            sigs.append(f"{ret} {name}({params})")
        return sigs

    def _referenced_types(self, source: str) -> set[str]:
        # Approximate the call graph between app classes. Must handle OBFUSCATED
        # (lowercase) class names like `c`, so we key off imports and `new`/extends
        # rather than an uppercase-initial assumption. Non-app names captured here
        # are harmless — callers/callees filter by the known class index.
        refs: set[str] = set()
        for imp in re.findall(r"^\s*import\s+([\w.$]+)\s*;", source, re.MULTILINE):
            refs.add(imp.rsplit(".", 1)[-1])
        refs |= set(re.findall(r"\bnew\s+([A-Za-z_$][\w$]*)", source))
        refs |= set(re.findall(r"\b(?:extends|implements)\s+([A-Za-z_$][\w$]*)", source))
        return refs

    # ----- slicing --------------------------------------------------------
    def slice(self, target_fqn: str) -> ContextSlice:
        info = self.classes.get(target_fqn)
        if info is None:
            # allow addressing by simple name when unambiguous
            matches = self._by_simple.get(target_fqn, [])
            if len(matches) == 1:
                info = self.classes[matches[0]]
            elif len(matches) > 1:
                raise KeyError(f"Ambiguous class {target_fqn!r}: {matches}")
            else:
                raise KeyError(f"Unknown class: {target_fqn!r}")

        callers = self._callers(info) if self.opts.slice_ast else []
        callees = self._callees(info) if self.opts.slice_ast else []
        call_sites = self._caller_call_sites(info) if self.opts.slice_ast else []

        # Anchors are scanned over the whole neighbourhood, including caller call
        # sites — that is how an anchor-poor class (a plain data holder) picks up
        # the framework signal from the code that uses it.
        anchor_source = info.source + "\n" + "\n".join(callers + callees + call_sites)
        anchors = find_sdk_anchors(anchor_source) if self.opts.inject_sdk_anchors else []

        return ContextSlice(
            target_class=info.fqn,
            source=info.source,
            caller_signatures=callers[: self.opts.max_callers],
            callee_signatures=callees[: self.opts.max_callees],
            caller_call_sites=call_sites,
            sdk_anchors=anchors,
            identifiers=self._obfuscated_identifiers(info),
        )

    def _callees(self, info: ClassInfo) -> list[str]:
        """Signatures of app classes that ``info`` constructs or declares."""
        out: list[str] = []
        for simple in sorted(info.referenced_types):
            for fqn in self._by_simple.get(simple, []):
                if fqn == info.fqn:
                    continue
                callee = self.classes[fqn]
                out.append(f"// {callee.fqn}")
                out.extend(callee.method_signatures[:3])
        return out

    def _callers(self, info: ClassInfo) -> list[str]:
        """Signatures of app classes that reference ``info``'s simple name."""
        out: list[str] = []
        for fqn, other in self.classes.items():
            if fqn == info.fqn:
                continue
            if info.simple in other.referenced_types:
                out.append(f"// {other.fqn}")
                out.extend(other.method_signatures[:2])
        return out

    def _caller_call_sites(self, info: ClassInfo, per_caller: int = 4) -> list[str]:
        """Source lines where other classes USE ``info`` (construct it, declare a
        variable of its type, or call its members).

        These carry the real cross-class signal — string literals passed to its
        constructor, SDK calls it is fed into — that a bare signature cannot. This
        is what lets the model name an anchor-poor data-holder class from how its
        callers treat it.
        """
        # Match the obfuscated simple name as a whole token, plus `varName.` uses
        # of a variable declared as that type.
        name_re = re.compile(rf"\b{re.escape(info.simple)}\b")
        out: list[str] = []
        for fqn, other in self.classes.items():
            if fqn == info.fqn or info.simple not in other.referenced_types:
                continue
            # variables declared with this type, e.g. `c cVar = ...`
            var_names = set(re.findall(rf"\b{re.escape(info.simple)}\s+([A-Za-z_$][\w$]*)", other.source))
            var_use_re = re.compile(r"|".join(re.escape(v) + r"\." for v in var_names)) if var_names else None

            picked = 0
            for line in other.source.splitlines():
                stripped = line.strip()
                if not stripped or stripped.startswith(("//", "*", "/*")):
                    continue
                if name_re.search(line) or (var_use_re and var_use_re.search(line)):
                    out.append(f"// in {other.simple}: {stripped}")
                    picked += 1
                    if picked >= per_caller:
                        break
        return out

    def identifier_count(self, fqn: str) -> int:
        """Approximate obfuscated-identifier count, used only to RANK classes for a
        capped run. Uses the fast regex extractor (no javalang parse, no call
        graph) so it stays cheap over thousands of decompiled files in a real app;
        exact extraction happens later in the full slice of the chosen classes."""
        info = self.classes.get(fqn)
        return len(self._identifiers_regex(info)) if info else 0

    def _obfuscated_identifiers(self, info: ClassInfo) -> list[Identifier]:
        # Prefer the AST: it distinguishes real fields/methods from method-body
        # locals (a `Mac mac` local or JADX's `Throwable th` must not be treated
        # as a field), and gives accurate access modifiers. Fall back to regex on
        # parse failure (JADX "bad code").
        # Preferred parser first, then the other, then regex as a last resort.
        order = ["treesitter", "javalang"] if self.opts.parser == "treesitter" else ["javalang"]
        for backend in order:
            try:
                if backend == "treesitter":
                    return self._identifiers_treesitter(info)
                if _HAVE_JAVALANG:
                    return self._identifiers_ast(info)
            except Exception:
                continue
        return self._identifiers_regex(info)

    def _identifiers_treesitter(self, info: ClassInfo) -> list[Identifier]:
        from .ts_backend import member_identifiers

        ids: list[Identifier] = []
        seen: set[str] = set()

        def add(kind: IdentifierKind, name: str, private: bool = False) -> None:
            if is_obfuscated_name(name, kind.value):
                ident = Identifier(kind=kind, name=name, qualifier=info.fqn, private=private)
                if ident.key not in seen:
                    seen.add(ident.key)
                    ids.append(ident)

        if is_obfuscated_name(info.simple):
            add(IdentifierKind.CLASS, info.simple)
        for kind, name, private in member_identifiers(info.source, info.simple):
            add(IdentifierKind.METHOD if kind == "method" else IdentifierKind.FIELD, name, private)
        return ids

    def _identifiers_ast(self, info: ClassInfo) -> list[Identifier]:
        ids: list[Identifier] = []
        seen: set[str] = set()

        def add(kind: IdentifierKind, name: str, private: bool = False) -> None:
            if is_obfuscated_name(name, kind.value):
                ident = Identifier(kind=kind, name=name, qualifier=info.fqn, private=private)
                if ident.key not in seen:
                    seen.add(ident.key)
                    ids.append(ident)

        if is_obfuscated_name(info.simple):
            add(IdentifierKind.CLASS, info.simple)

        tree = javalang.parse.parse(info.source)
        for type_decl in (tree.types or []):
            if getattr(type_decl, "name", None) != info.simple:
                continue
            for member in getattr(type_decl, "body", []) or []:
                T = type(member).__name__
                if T == "MethodDeclaration":
                    add(IdentifierKind.METHOD, member.name, "private" in member.modifiers)
                elif T == "FieldDeclaration":
                    for d in member.declarators:
                        add(IdentifierKind.FIELD, d.name, "private" in member.modifiers)
            break
        return ids

    def _identifiers_regex(self, info: ClassInfo) -> list[Identifier]:
        ids: list[Identifier] = []
        seen: set[str] = set()

        def add(kind: IdentifierKind, name: str, qualifier: str, private: bool = False) -> None:
            if is_obfuscated_name(name, kind.value):
                ident = Identifier(kind=kind, name=name, qualifier=qualifier, private=private)
                if ident.key not in seen:
                    seen.add(ident.key)
                    ids.append(ident)

        if is_obfuscated_name(info.simple):
            add(IdentifierKind.CLASS, info.simple, info.fqn)

        for m in _METHOD_SIG_RE.finditer(info.source):
            name = m.group(2)
            head = m.group(0).split("(", 1)[0]           # modifiers + return type + name
            add(IdentifierKind.METHOD, name, info.fqn, private="private" in head.split())

        for m in _FIELD_DECL_RE.finditer(info.source):
            fname = m.group(2)
            add(IdentifierKind.FIELD, fname, info.fqn, private="private" in m.group(0).split())

        return ids


def slice_class(root: Path, target_fqn: str, options: ContextOptions | None = None) -> ContextSlice:
    """Convenience: index ``root`` and slice a single class."""
    return AstSlicer(options).index_dir(root).slice(target_fqn)
