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
    members: dict[str, dict[str, str]] = field(default_factory=dict)

    def original_class(self, obfuscated_fqn: str) -> str | None:
        return self.classes.get(obfuscated_fqn)

    def original_member(self, obfuscated_fqn: str, obfuscated_member: str) -> str | None:
        return self.members.get(obfuscated_fqn, {}).get(obfuscated_member)


_CLASS_RE = re.compile(r"^([\w.$]+)\s*->\s*([\w.$]+):\s*$")
# e.g. "    java.lang.String decryptPayload(java.lang.String) -> b"
_MEMBER_RE = re.compile(
    r"^\s+(?:\d+:\d+:)?[\w.$\[\]]+\s+([\w$<>]+)\s*(?:\([^)]*\))?\s*->\s*([\w$<>]+)\s*$"
)


def parse_mapping(path: Path) -> R8Mapping:
    mapping = R8Mapping()
    current_obf_class: str | None = None

    for raw in Path(path).read_text(encoding="utf-8", errors="replace").splitlines():
        if not raw.strip() or raw.lstrip().startswith("#"):
            continue
        cm = _CLASS_RE.match(raw)
        if cm:
            original, obfuscated = cm.group(1), cm.group(2)
            mapping.classes[obfuscated] = original
            mapping.members.setdefault(obfuscated, {})
            current_obf_class = obfuscated
            continue
        mm = _MEMBER_RE.match(raw)
        if mm and current_obf_class is not None:
            original_member, obfuscated_member = mm.group(1), mm.group(2)
            mapping.members[current_obf_class][obfuscated_member] = original_member

    return mapping
