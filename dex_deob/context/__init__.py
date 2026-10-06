"""Context engine — AST-guided context injection (the key contribution).

Slices each obfuscated class down to its own AST plus the signatures of its
immediate neighbours, and anchors it with framework references R8 cannot rename.
"""

from .ast_slicer import AstSlicer, slice_class
from .sdk_anchors import find_sdk_anchors, SDK_PREFIXES

__all__ = ["AstSlicer", "slice_class", "find_sdk_anchors", "SDK_PREFIXES"]
