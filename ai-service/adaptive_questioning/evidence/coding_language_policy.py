"""Language rules grounded in the skill and the requirements of the question."""
from __future__ import annotations

import os
import re
import unicodedata

from .code_runner import COMPILED_LANGUAGES, SupportedLanguage
from .models import Mode, Snapshot, Turn

_ALGORITHM_SKILLS = frozenset({
    "algorithm", "algorithms", "algorithm design", "algorithmic problem solving",
    "data structures", "data structures and algorithms", "data structures algorithms",
    "algorithms and data structures", "dsa", "dsa fundamentals",
    "thuat toan", "giai thuat", "cau truc du lieu", "cau truc du lieu va thuat toan",
    "cau truc du lieu va giai thuat", "thuat toan va cau truc du lieu",
    "dynamic programming", "graph algorithms", "quy hoach dong", "thuat toan do thi",
})
_LANGUAGE_NAMES: dict[SupportedLanguage, tuple[str, ...]] = {
    "python": ("python", "python3", "python 3"),
    "javascript": ("javascript", "java script", "js", "node js", "nodejs"),
    "sql": ("sql", "sqlite"),
    "java": ("java", "java se"),
    "cpp": ("c++", "cpp", "cplusplus", "c plus plus"),
    "go": ("go", "golang", "go lang"),
}
_LANGUAGE_BY_NAME = {name: language for language, names in _LANGUAGE_NAMES.items() for name in names}
_LANGUAGE_PATTERN = "|".join(map(re.escape, sorted(_LANGUAGE_BY_NAME, key=len, reverse=True)))
_NAMED_LANGUAGE = re.compile(
    rf"\b(?:in|using|use|bang|su dung|voi)\s+({_LANGUAGE_PATTERN})(?=\s|$)"
)
_LANGUAGE_ARTIFACT = re.compile(
    rf"\b({_LANGUAGE_PATTERN})\s+(?:functions?|programs?|code|modules?|queries|query|streams?|goroutines?)\b"
)


def _normalize(value: str) -> str:
    folded = unicodedata.normalize("NFKD", value.casefold().replace("đ", "d"))
    text = "".join(character for character in folded if not unicodedata.combining(character))
    return re.sub(r"[^a-z0-9+]+", " ", text).strip()


def is_algorithm_skill(*labels: str) -> bool:
    return any(_normalize(label).removeprefix("danh gia kien thuc thuc hanh ") in _ALGORITHM_SKILLS
               for label in labels)


def required_language(skill_id: str, skill_name: str, requirement: str) -> SupportedLanguage | None:
    for label in (skill_id, skill_name):
        name = _normalize(label).removesuffix(" programming").removeprefix("lap trinh ")
        if name in _LANGUAGE_BY_NAME:
            return _LANGUAGE_BY_NAME[name]
    grounded_requirement = _normalize(requirement)
    match = _NAMED_LANGUAGE.search(grounded_requirement) or _LANGUAGE_ARTIFACT.search(grounded_requirement)
    return _LANGUAGE_BY_NAME[match[1]] if match else None


def available_coding_languages() -> list[SupportedLanguage]:
    languages: list[SupportedLanguage] = ["python", "javascript", "sql"]
    if os.getenv("CODE_RUNNER_COMPILED") == "true":
        languages.extend(language for language in _LANGUAGE_NAMES if language in COMPILED_LANGUAGES)
    return languages


def turn_coding_language(snapshot: Snapshot, turn: Turn) -> SupportedLanguage | None:
    if turn.question.coding_spec:
        return turn.question.coding_spec.language
    if turn.mode not in (Mode.CODING, Mode.DEBUGGING):
        return None
    state = snapshot.objectives.get(turn.objective_id)
    skill_id = state.objective.skill_id if state else turn.skill_id
    skill_name = next((skill.jd_skill_name for skill in snapshot.skills if skill.jd_skill_id == skill_id), "")
    return required_language(skill_id, skill_name, state.objective.claim if state else "")
