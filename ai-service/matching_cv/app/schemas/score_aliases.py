"""In-place compatibility mapping shared by matching response validators."""
from typing import TypeVar

T = TypeVar("T")


def sync_score_aliases(data: T) -> T:
    if isinstance(data, dict):
        if "matching_score" in data and "bounded_display_score" not in data:
            data["bounded_display_score"] = data["matching_score"]
        elif "bounded_display_score" in data and "matching_score" not in data:
            data["matching_score"] = data["bounded_display_score"]
        if data.get("raw_score") is not None and data.get("raw_model_score") is None:
            data["raw_model_score"] = data["raw_score"]
        elif data.get("raw_model_score") is not None and data.get("raw_score") is None:
            data["raw_score"] = data["raw_model_score"]
    return data
