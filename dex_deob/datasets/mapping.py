"""Parse R8/ProGuard ``mapping.txt`` into ground truth.

The mapping file records exactly how R8 renamed everything, so (original GitHub
source + mapping.txt) gives the true name behind every obfuscated identifier
(slide 7). Format:

    com.example.NetworkManager -> com.example.a:
        java.lang.String decryptPayload(java.lang.String) -> b
        java.lang.String authToken -> c

Note the direction: ``original -> obfuscated``. We invert it so the obfuscated
name (what appears in JADX output) looks up the original.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class R8Mapping:
    # obfuscated FQN -> original FQN
    classes: dict[str, str] = field(default_factory=dict)
    # obfuscated FQN -> { obfuscated member name -> original member name }
    members: dict[str, dict[str, str]] = field(default_factory=dict)   # fields + methods
    fields: dict[str, dict[str, str]] = field(default_factory=dict)
    methods: dict[str, dict[str, str]] = field(default_factory=dict)
    # obfuscated FQN -> source file name (e.g. "Foo.kt"), from R8's sourceFile records
    source_files: dict[str, str] = field(default_factory=dict)

    def original_class(self, obfuscated_fqn: str) -> str | None:
        return self.classes.get(obfuscated_fqn)

    def is_kotlin(self, obfuscated_fqn: str) -> bool:
        """True if R8 recorded a .kt source file for this class."""
        return self.source_files.get(obfuscated_fqn, "").endswith(".kt")

    def original_member(self, obfuscated_fqn: str, obfuscated_member: str, kind: str | None = None) -> str | None:
        """Original name of a member. Pass kind="field"/"method" when known: R8 can
        give a field and a method the same obfuscated name in one class."""
        if kind == "field":
            return self.fields.get(obfuscated_fqn, {}).get(obfuscated_member)
        if kind == "method":
            return self.methods.get(obfuscated_fqn, {}).get(obfuscated_member)
        return self.members.get(obfuscated_fqn, {}).get(obfuscated_member)


_SOURCE_FILE_RE = re.compile(r'"id"\s*:\s*"sourceFile".*?"fileName"\s*:\s*"([^"]+)"')
_CLASS_RE = re.compile(r"^(\S+)\s*->\s*(\S+):\s*$")
# e.g. "    java.lang.String decryptPayload(java.lang.String) -> b"
# A member line, in the forms R8 actually writes:
#     java.lang.String authToken -> c                                  (field)
#     java.lang.String sign(java.lang.String) -> b                     (method)
#     0:5:java.lang.String sign(java.lang.String):21:22 -> b           (method + line info)
#     1:3:void com.x.Other.helper():10:12 -> a                         (inline frame)
#     kotlin.jvm.functions.Function2 lambda-1 -> b                     (Kotlin name with '-')
_MEMBER_RE = re.compile(
    r"^\s+(?:\d+:\d+:)?"            # optional obfuscated line range
    r"(?P<type>\S+)\s+"             # return / field type
    r"(?P<name>[^\s(]+)"            # original name (may be qualified for inline frames)
    r"(?P<args>\([^)]*\))?"         # argument list => method
    r"(?::\d+(?::\d+)?)?"           # optional original line range
    r"\s*->\s*(?P<obf>\S+)\s*$"
)


def parse_mapping(path: Path) -> R8Mapping:
    mapping = R8Mapping()
    current_obf_class: str | None = None

    for raw in Path(path).read_text(encoding="utf-8", errors="replace").splitlines():
        if not raw.strip():
            continue
        if raw.lstrip().startswith("#"):
            # e.g. '# {"id":"sourceFile","fileName":"Foo.kt"}' right after a class line
            sf = _SOURCE_FILE_RE.search(raw)
            if sf and current_obf_class is not None:
                mapping.source_files.setdefault(current_obf_class, sf.group(1))
            continue
        cm = _CLASS_RE.match(raw)
        if cm:
            original, obfuscated = cm.group(1), cm.group(2)
            mapping.classes[obfuscated] = original
            mapping.members.setdefault(obfuscated, {})
            mapping.fields.setdefault(obfuscated, {})
            mapping.methods.setdefault(obfuscated, {})
            current_obf_class = obfuscated
            continue
        mm = _MEMBER_RE.match(raw)
        if not mm or current_obf_class is None:
            continue
        name, obf = mm.group("name"), mm.group("obf")
        if "." in name:
            # Inline frame: describes code inlined from another method, not the
            # method this obfuscated name belongs to.
            continue
        table = mapping.methods if mm.group("args") is not None else mapping.fields
        # First mapping wins: later lines for the same method are just more line
        # ranges; for overloads sharing one obfuscated name it is a best effort.
        table[current_obf_class].setdefault(obf, name)
        mapping.members[current_obf_class].setdefault(obf, name)

    return mapping
