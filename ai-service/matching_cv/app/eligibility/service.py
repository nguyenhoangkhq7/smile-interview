"""Two-stage extraction with validation before rule evaluation."""
from collections import OrderedDict
import hashlib
import json
import logging
import re
import threading

from pydantic import ValidationError

from app.provider_routing import background_key
from app.stage_checkpoint import refresh_job_id

from .groups import Assessment, leaves, valid_connector
from .models import Education, EligibilityReport, Group, Manual, Observations, Period, Requirement, Requirements
from .policy import distinct_requirements, in_scope
from .prompts import CV_PROMPT, JD_PROMPT
from .work_history import analysis_month, grounded_role

logger = logging.getLogger(__name__)

_ELIGIBILITY_CACHE_LOCK = threading.Lock()
_ELIGIBILITY_CACHE: OrderedDict[tuple[str, ...], EligibilityReport] = OrderedDict()
_EXPERIENCE_ALTERNATIVE = re.compile(
    r"\b(?:or\s+(?:equivalent\s+)?(?:(?:practical|professional|relevant|work)\s+)?experience"
    r"|hoặc\s+kinh\s+nghiệm)\b", re.I,
)


def clear_eligibility_cache() -> None:
    """Clear in-memory LRU eligibility cache."""
    with _ELIGIBILITY_CACHE_LOCK:
        _ELIGIBILITY_CACHE.clear()


def grounded(quote: str, source: str) -> bool:
    return " ".join(quote.split()) in " ".join(source.split())


def preserve_experience_alternative(condition: Requirement) -> Requirement:
    if isinstance(condition, Education) and _EXPERIENCE_ALTERNATIVE.search(condition.quote):
        return Manual(type="manual", priority=condition.priority, quote=condition.quote)
    return condition


def prepare(condition: Requirement, jd: str) -> Requirement:
    if not isinstance(condition, Group):
        return preserve_experience_alternative(condition)
    # Never silently weaken an AND or strengthen an OR by dropping a branch.
    for child in condition.children:
        if not grounded(child.quote, condition.quote):
            raise ValueError("Child quote outside the parent requirement")
        if child.priority != condition.priority or not in_scope(child, jd):
            return Manual(type="manual", priority=condition.priority, quote=condition.quote)
    if not valid_connector(condition):
        raise ValueError("Unverified group operator")
    if condition.logic == "AND" and sum(c.type in ("education", "academic_status") for c in condition.children) > 1:
        return Manual(type="manual", priority=condition.priority, quote=condition.quote)
    return condition.model_copy(update={"children": [prepare(c, jd) for c in condition.children]})


def verified_conditions(parsed: Requirements, jd: str):
    conditions = {}
    partial = parsed._partial
    for i, condition in enumerate(parsed.conditions, 1):
        if not grounded(condition.quote, jd):
            partial = True
        elif in_scope(condition, jd):
            try:
                conditions[f"C{i}"] = prepare(condition, jd)
            except ValueError:
                partial = True
                conditions[f"C{i}"] = Manual(type="manual", priority=condition.priority, quote=condition.quote)
    return distinct_requirements(conditions), partial


async def extract_json(prompt, payload, schema):
    from matching_cv.app.core.config import settings
    from matching_cv.app.services.llm_service import (
        get_shared_async_openai_client,
        matching_json_chat,
    )
    from matching_cv.app.services.model_routing import run_matching_model

    key = background_key(settings.OPENROUTER_API_KEY)
    if not key or key in ("not_configured", "your_openrouter_api_key_here"):
        raise ValueError("Missing matching model credentials")
    client = get_shared_async_openai_client(
        api_key=key,
        base_url=settings.OPENROUTER_BASE_URL,
        timeout=settings.PIPELINE_LLM_TIMEOUT_SECONDS,
    )
    messages = [
        {"role": "system", "content": prompt + "\nJSON schema:\n" + json.dumps(schema.model_json_schema())},
        {"role": "user", "content": json.dumps(payload, ensure_ascii=False)},
    ]
    response, _ = await run_matching_model(
        f"eligibility_{schema.__name__.lower()}",
        lambda model: matching_json_chat(client, model, messages),
        primary_model=settings.OPENROUTER_MODEL,
    )
    return parse_response(schema, response.choices[0].message.content or "")


def parse_response(schema, content: str):
    """Salvage independent rows only. An invalid nested group is never split."""
    try:
        return schema.model_validate_json(content)
    except ValidationError as error:
        field = "conditions" if schema is Requirements else "records"
        payload = json.loads(content)
        rows = payload.get(field) if isinstance(payload, dict) else None
        if not isinstance(rows, list):
            raise
        bad = {issue["loc"][1] for issue in error.errors() if len(issue["loc"]) > 1
               and issue["loc"][0] == field and isinstance(issue["loc"][1], int)}
        if not bad or len(bad) == len(rows):
            raise
        parsed = schema.model_validate({field: [row for i, row in enumerate(rows) if i not in bad]})
        if isinstance(parsed, Requirements):
            parsed._partial = True
        else:
            parsed._invalid_ids = {str(rows[i].get("condition_id", "")) if isinstance(rows[i], dict) else ""
                                   for i in bad}
        return parsed


def group_evidence(observations, conditions, cv_text):
    records = {key: [] for key in conditions}
    as_of = analysis_month()
    had_invalid = set(observations._invalid_ids)
    for item in observations.records:
        key = item.condition_id
        if key not in conditions or item.type != conditions[key].type or not grounded(item.quote, cv_text):
            had_invalid.add(key)
        else:
            if isinstance(item, Period) and item.scope == "role" and item.relevance != "unrelated":
                item = grounded_role(item, cv_text, as_of)
            records[key].append(item)
    invalid = {key for key in had_invalid if key not in conditions or not records[key]}
    return records, invalid


async def collect_evidence(conditions, cv_text, extract):
    requested = {key: c.model_dump() for key, c in conditions.items() if c.type != "manual"}
    if requested:
        try:
            data = await extract(CV_PROMPT, {"conditions": requested, "cv": cv_text}, Observations)
            return group_evidence(data, conditions, cv_text)
        except Exception as error:
            logger.warning("Eligibility CV extraction unavailable (%s)", type(error).__name__)
            return {key: [] for key in conditions}, set(requested)
    return {key: [] for key in conditions}, set()


async def check_eligibility(cv_text: str, jd_text: str, extract=extract_json) -> EligibilityReport:
    from matching_cv.app.core.config import settings

    use_cache = extract is extract_json and settings.MATCHING_CV_DOC_CACHE_ENABLED
    cache_key: tuple[str, ...] | None = None
    if use_cache:
        cache_key = (
            analysis_month(),
            str(refresh_job_id.get() or ""),
            hashlib.sha256(cv_text.encode("utf-8")).hexdigest(),
            hashlib.sha256(jd_text.encode("utf-8")).hexdigest(),
            str(settings.OPENROUTER_MODEL or ""),
            settings.MATCHING_CV_FALLBACK_MODEL,
        )
        with _ELIGIBILITY_CACHE_LOCK:
            cached = _ELIGIBILITY_CACHE.get(cache_key)
            if cached is not None:
                _ELIGIBILITY_CACHE.move_to_end(cache_key)
                return cached.model_copy(deep=True)

    try:
        parsed = await extract(JD_PROMPT, {"jd": jd_text}, Requirements)
    except Exception as error:
        logger.warning("Eligibility JD extraction unavailable (%s)", type(error).__name__)
        return EligibilityReport(state="unavailable")

    conditions, partial = verified_conditions(parsed, jd_text)
    targets = dict(leaf for key, condition in conditions.items() for leaf in leaves(key, condition))
    records, invalid = await collect_evidence(targets, cv_text, extract)
    assessment = Assessment(records, invalid, cv_text)
    results = [assessment.result(key, condition) for key, condition in conditions.items()]
    report = EligibilityReport(state="partial" if partial or invalid else "complete", results=results)
    if report.state == "complete" and cache_key is not None and settings.MATCHING_CV_DOC_CACHE_MAX_SIZE > 0:
        with _ELIGIBILITY_CACHE_LOCK:
            _ELIGIBILITY_CACHE[cache_key] = report.model_copy(deep=True)
            _ELIGIBILITY_CACHE.move_to_end(cache_key)
            while len(_ELIGIBILITY_CACHE) > settings.MATCHING_CV_DOC_CACHE_MAX_SIZE:
                _ELIGIBILITY_CACHE.popitem(last=False)
    return report
