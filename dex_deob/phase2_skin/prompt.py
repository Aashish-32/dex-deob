"""Prompt construction for Phase 2.

Turns a :class:`ContextSlice` into the minimal, high-signal prompt that is the
whole point of the AST-guided approach: the target class, just its neighbours'
signatures, the SDK anchors, and an explicit list of names to recover.
"""

from __future__ import annotations

from ..types import ContextSlice

SYSTEM_PROMPT = (
    "You are a reverse-engineering assistant. Android code has been obfuscated by "
    "R8/ProGuard, which replaced class, method, and field names with meaningless "
    "identifiers (a, b, c). Using the structure of the code and the framework APIs "
    "it calls, infer a descriptive, idiomatic Java name for each obfuscated "
    "identifier. Framework/SDK names (android.*, java.*) are already correct and "
    "must NOT be renamed. Respond ONLY with JSON matching the requested schema."
)


def _bullet(items: list[str]) -> str:
    return "\n".join(f"  {s}" for s in items) if items else "  (none)"


def build_prompt(slice_: ContextSlice) -> str:
    """Build the user prompt for one class slice."""
    targets = "\n".join(
        f"  - {i.kind.value}: {i.name}" for i in slice_.identifiers
    ) or "  (no obfuscated identifiers detected)"

    return f"""\
# Target class: {slice_.target_class}

## Source (skeleton)
```java
{slice_.source.strip()}
```

## Immediate callees (what this class uses)
{_bullet(slice_.callee_signatures)}

## Immediate callers (what uses this class)
{_bullet(slice_.caller_signatures)}

## Call sites (how other classes use this one — literals and SDK calls are strong hints)
{_bullet(slice_.caller_call_sites)}

## SDK anchors (non-renamable framework references — strong hints)
{_bullet(slice_.sdk_anchors)}

## Identifiers to recover
{targets}

## Task
For each identifier above, propose a descriptive new name. Return JSON:
{{"renames": [{{"old": "<current>", "new": "<descriptive>", "confidence": 0.0-1.0}}]}}
Only include identifiers from the list. Use lowerCamelCase for methods/fields and
UpperCamelCase for classes. Do not rename framework symbols.
"""
