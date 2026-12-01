"""Request-scoped progress events for the CV–JD analysis stream."""

from collections.abc import Awaitable, Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from enum import StrEnum


class Phase(StrEnum):
    MATCHING = "MATCHING"
    SKILL_GAPS = "SKILL_GAPS"


class Step(StrEnum):
    VALIDATE_INPUT = "VALIDATE_INPUT"
    EXTRACT_SKILLS = "EXTRACT_SKILLS"
    RETRIEVE_SKILLS = "RETRIEVE_SKILLS"
    WEIGHT_REQUIREMENTS = "WEIGHT_REQUIREMENTS"
    BUILD_GRAPH = "BUILD_GRAPH"
    SCORE_MATCH = "SCORE_MATCH"
    ASSEMBLE_MATCH = "ASSEMBLE_MATCH"
    PREPARE_EVIDENCE = "PREPARE_EVIDENCE"
    ESTIMATE_PROFICIENCY = "ESTIMATE_PROFICIENCY"
    DETECT_GAPS = "DETECT_GAPS"


ProgressListener = Callable[[Phase, Step], Awaitable[None] | None]
_listener: ContextVar[ProgressListener | None] = ContextVar("analysis_progress_listener", default=None)


@contextmanager
def listen_for_steps(listener: ProgressListener) -> Iterator[None]:
    token = _listener.set(listener)
    try:
        yield
    finally:
        _listener.reset(token)


def report_step(phase: Phase, step: Step) -> Awaitable[None] | None:
    listener = _listener.get()
    return listener(phase, step) if listener is not None else None


async def report_async_step(phase: Phase, step: Step) -> None:
    delivered = report_step(phase, step)
    if delivered is not None:
        await delivered
