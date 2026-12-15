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
_FRAMEWORK_LANGUAGES: dict[str, SupportedLanguage] = {
    "spring boot": "java", "springboot": "java", "junit": "java",
    "react": "javascript", "reactjs": "javascript", "node js": "javascript",
    "expressjs": "javascript", "nestjs": "javascript", "jest": "javascript",
}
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
        if name in _FRAMEWORK_LANGUAGES:
            return _FRAMEWORK_LANGUAGES[name]
    grounded_requirement = _normalize(requirement)
    match = _NAMED_LANGUAGE.search(grounded_requirement) or _LANGUAGE_ARTIFACT.search(grounded_requirement)
    return _LANGUAGE_BY_NAME[match[1]] if match else None


def available_coding_languages() -> list[SupportedLanguage]:
    languages: list[SupportedLanguage] = ["python", "javascript", "sql"]
    if os.getenv("CODE_RUNNER_COMPILED") == "true":
        languages.extend(language for language in _LANGUAGE_NAMES if language in COMPILED_LANGUAGES)
    return languages


def execution_contract(language: SupportedLanguage) -> str:
    """Mirror the runner's actual argument binding and comparison format."""
    base = ("Use a complete coding_spec and set requires_code=true. Provide a starter, a complete "
            "reference_solution, a small sample and a distinct hidden case. Check each by hand. ")
    if language == "sql":
        return base + ("Use SQLite, empty entry_point, starter_code as SQL comment, setup_sql with CREATE "
                       "TABLE only. Each input_data contains standalone SQL INSERTs. expected_output is "
                       "a JSON array of row arrays, e.g. [[1,2],[2,0]]. Never use objects or column names. "
                       "Use deterministic ordering and an explicit tie rule. Include hidden rows with tied "
                       "primary values that expose a reversed tie order. Make JOIN necessary by using "
                       "fields from both tables or unmatched rows that change the correct result.")
    if language in COMPILED_LANGUAGES:
        return base + ("Provide a full standalone program, empty entry_point and setup_sql. Use raw stdin "
                       "and stdout strings. State the exact format including line breaks in the problem.")
    return base + (f"Write a pure {language} function with one parameter, entry_point equal to the bare "
                   "function name, no setup_sql. input_data is the JSON value of that one argument. "
                   "For a list use [1,2] directly, never [[1,2]], never an args wrapper. Return a value "
                   "instead of printing. expected_output is its JSON serialization, no wrapper. Use only "
                   "deterministic data. For time or state, pass a short ordered event list with integer "
                   "timestamps and initialize state inside each call. Each test starts fresh. Use string "
                   "keys for JSON objects and arrays for ordered pairs. Do not serialize the returned "
                   "object inside the function. No external dependencies, I/O, exports or real timers.")


def turn_coding_language(snapshot: Snapshot, turn: Turn) -> SupportedLanguage | None:
    if turn.question.coding_spec:
        return turn.question.coding_spec.language
    if turn.mode not in (Mode.CODING, Mode.DEBUGGING):
        return None
    state = snapshot.objectives.get(turn.objective_id)
    skill_id = state.objective.skill_id if state else turn.skill_id
    skill_name = next((skill.jd_skill_name for skill in snapshot.skills if skill.jd_skill_id == skill_id), "")
    return required_language(skill_id, skill_name, state.objective.claim if state else "")
