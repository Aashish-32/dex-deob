"""Phase 2 (Skin): an off-the-shelf LLM paints meaningful names onto the skeleton."""

from .llm_client import LLMClient, build_client
from .prompt import build_prompt
from .schema import IDENTIFIER_MAP_SCHEMA, parse_rename_response

__all__ = [
    "LLMClient",
    "build_client",
    "build_prompt",
    "IDENTIFIER_MAP_SCHEMA",
    "parse_rename_response",
]
