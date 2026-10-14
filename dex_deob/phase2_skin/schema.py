"""Schema-constrained output for Phase 2 (slide 5, step 3).

We force the model to return a strict JSON object mapping each obfuscated
identifier to a recovered name plus a confidence score, rather than free prose.
This both makes the output machine-applicable and lets us drop low-confidence
guesses before they ever touch the source.
"""

from __future__ import annotations

import json
import re

from ..types import Identifier, Rename

# JSON schema passed to backends that support constrained decoding
# (Ollama's ``format`` field / OpenAI structured outputs).
IDENTIFIER_MAP_SCHEMA: dict = {
    "type": "object",
    "properties": {
        "renames": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "old": {"type": "string"},
                    "new": {"type": "string"},
                    "confidence": {"type": "number", "minimum": 0, "maximum": 1},
                },
                "required": ["old", "new", "confidence"],
            },
        }
    },
    "required": ["renames"],
}

_NEW_NAME_RE = re.compile(r"^[A-Za-z_$][\w$]*$")

# Java reserved words and literals, which are never valid names. The model once
# named a constant `default`: one syntax error in a central utility class failed
# ~40 files that depend on it (Taskbar, docs/JOURNEY.md section 25).
JAVA_RESERVED = frozenset("""
    abstract assert boolean break byte case catch char class const continue default do
    double else enum extends final finally float for goto if implements import instanceof
    int interface long native new package private protected public return short static
    strictfp super switch synchronized this throw throws transient try void volatile while
    true false null _
""".split())
# Contextual keywords: legal as field, method or variable names, not as class names.
JAVA_RESTRICTED_TYPE_NAMES = frozenset({"var", "yield", "record", "sealed", "permits"})


def is_valid_name(name: str, kind: str | None = None) -> bool:
    """A legal Java identifier that isn't a reserved word or literal (nor, for a
    class, a contextual keyword such as `record`)."""
    if not _NEW_NAME_RE.match(name) or name in JAVA_RESERVED:
        return False
    return not (kind == "class" and name in JAVA_RESTRICTED_TYPE_NAMES)


def _extract_json(text: str) -> str:
    """Pull the first balanced JSON object out of a model response.

    Models sometimes wrap JSON in ```json fences or add a sentence before it.
    """
    fenced = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, re.DOTALL)
    if fenced:
        return fenced.group(1)
    start = text.find("{")
    if start == -1:
        raise ValueError("No JSON object found in model response")
    depth = 0
    for i in range(start, len(text)):
        if text[i] == "{":
            depth += 1
        elif text[i] == "}":
            depth -= 1
            if depth == 0:
                return text[start : i + 1]
    raise ValueError("Unbalanced JSON object in model response")


def parse_rename_response(
    text: str,
    identifiers: list[Identifier],
) -> list[Rename]:
    """Parse model output into validated :class:`Rename` objects.

    ``identifiers`` is the list we asked about; we match returned ``old`` names
    back to them so the rename carries the correct kind/qualifier, and silently
    discard entries for identifiers we never requested or with invalid names.
    """
    data = json.loads(_extract_json(text))
    by_name: dict[str, Identifier] = {i.name: i for i in identifiers}

    # One rename per identifier: models sometimes return several candidates for
    # the same old name; keep the highest-confidence one so it isn't scored twice.
    best: dict[str, Rename] = {}
    for entry in data.get("renames", []):
        old = str(entry.get("old", "")).strip()
        new = str(entry.get("new", "")).strip()
        try:
            conf = float(entry.get("confidence", 0.0))
        except (TypeError, ValueError):
            conf = 0.0

        ident = by_name.get(old)
        if ident is None or not new or new == old:
            continue
        if not is_valid_name(new, ident.kind.value):
            continue
        rename = Rename(identifier=ident, new_name=new, confidence=max(0.0, min(1.0, conf)))
        if ident.key not in best or rename.confidence > best[ident.key].confidence:
            best[ident.key] = rename
    return list(best.values())
