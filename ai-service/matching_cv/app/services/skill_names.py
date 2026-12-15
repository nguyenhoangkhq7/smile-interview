"""Lightweight skill-name comparison without extraction service dependencies."""
import re


def normalize_skill_name(text: str) -> str:
    """Normalize skill name for robust string comparison (alphanumeric, casefolded)."""
    return re.sub(r"[^\w]+|_+", " ", text.casefold()).strip()
