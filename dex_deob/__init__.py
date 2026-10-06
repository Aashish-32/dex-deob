"""dex_deob — two-phase LLM de-obfuscation of Android DEX bytecode.

Pipeline: JADX (skeleton) -> AST context slicing -> LLM (skin) -> re-assembly -> validation.
"""

__version__ = "0.1.0"
