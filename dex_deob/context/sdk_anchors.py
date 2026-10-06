"""SDK anchor detection.

R8/ProGuard cannot rename references into the Android framework or the Java
standard library — those symbols live outside the app and must keep their real
names. That makes them the strongest semantic signal in otherwise-anonymous
code: seeing ``HttpURLConnection.setRequestProperty("Authorization", c)`` tells
the model far more about method ``b`` than its name ever could.

This module finds such references so the context slice can surface them as
"anchors" in the prompt (slide 5, step 2).
"""

from __future__ import annotations

import re

# Package prefixes whose symbols survive obfuscation. Extend freely — order does
# not matter, longest-prefix wins is not required since these are disjoint.
SDK_PREFIXES: tuple[str, ...] = (
    "android.",
    "androidx.",
    "java.",
    "javax.",
    "kotlin.",
    "kotlinx.",
    "dalvik.",
    "org.json.",
    "org.w3c.",
    "org.xml.",
)

# High-value framework classes worth anchoring even when referenced unqualified
# (JADX often emits them without the full package after import resolution).
NOTABLE_SIMPLE_NAMES: frozenset[str] = frozenset({
    "HttpURLConnection", "URL", "URLConnection", "Socket", "SSLSocket",
    "Cipher", "KeyStore", "KeyGenerator", "SecretKey", "MessageDigest", "Mac",
    "SharedPreferences", "SQLiteDatabase", "ContentResolver", "Intent",
    "PackageManager", "TelephonyManager", "LocationManager", "WebView",
    "Base64", "Build", "Settings", "Uri",
})

# Matches a fully-qualified reference like android.security.keystore.KeyGenParameterSpec
_FQN_RE = re.compile(r"\b((?:[a-z][a-zA-Z0-9]*\.){2,}[A-Z][A-Za-z0-9_]*)\b")
# Matches a notable simple-name class usage, e.g. `new Cipher(` or `Cipher.getInstance`
_SIMPLE_RE = re.compile(r"\b([A-Z][A-Za-z0-9_]*)\b")


def find_sdk_anchors(source: str, limit: int = 25) -> list[str]:
    """Return a de-duplicated, ordered list of SDK references found in ``source``.

    Ordered by first appearance so the most structurally prominent anchors
    (class declaration area, field types) come first when we truncate.
    """
    seen: dict[str, None] = {}

    for m in _FQN_RE.finditer(source):
        fqn = m.group(1)
        if any(fqn.startswith(p) for p in SDK_PREFIXES):
            seen.setdefault(fqn, None)

    for m in _SIMPLE_RE.finditer(source):
        name = m.group(1)
        if name in NOTABLE_SIMPLE_NAMES:
            seen.setdefault(name, None)

    return list(seen.keys())[:limit]
