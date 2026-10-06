"""Heuristics for recognising R8/ProGuard-obfuscated identifiers.

R8's default name generator produces short names drawn from a small alphabet
(``a``, ``b``, ..., ``aa``, ``ab`` ...), occasionally with digits. We only want
to ask the LLM to rename names that actually look obfuscated — renaming
``onCreate`` or ``toString`` would be noise and could break overrides.
"""

from __future__ import annotations

import keyword
import re

# Single or multi letter, optionally trailing digits: a, b, aa, c1, zz9
_OBFUSCATED_RE = re.compile(r"^[a-z]{1,3}[0-9]{0,3}$")

# Names that are short but meaningful / must not be touched.
_PROTECTED: frozenset[str] = frozenset({
    "id", "db", "io", "ok", "os", "ui", "ip", "it", "to", "on", "of", "up",
    "get", "set", "put", "add", "run", "map", "key", "val", "new", "max", "min",
}) | frozenset(keyword.kwlist)

# Lifecycle / override methods that keep their names regardless of length.
_FRAMEWORK_METHODS: frozenset[str] = frozenset({
    "onCreate", "onStart", "onResume", "onPause", "onStop", "onDestroy",
    "onClick", "onBind", "onReceive", "run", "call", "toString", "hashCode",
    "equals", "compareTo", "close", "flush", "write", "read", "main",
})


def is_obfuscated_name(name: str, kind: str = "") -> bool:
    """True if ``name`` looks like an R8-generated identifier worth recovering."""
    if not name or name in _PROTECTED or name in _FRAMEWORK_METHODS:
        return False
    if name.startswith("$") or name.startswith("_"):
        # Synthetic/compiler names — leave them alone.
        return False
    return bool(_OBFUSCATED_RE.match(name))
