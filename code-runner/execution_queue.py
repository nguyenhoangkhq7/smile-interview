"""Bounded, prioritized execution shared by the sandbox workers."""

from collections import deque
from concurrent.futures import Future
from dataclasses import dataclass, field
from threading import Condition, Thread
from time import monotonic
from typing import Callable, Generic, Literal, TypeVar
from uuid import UUID, uuid4

T = TypeVar("T")
Purpose = Literal["submission", "reference", "preview"]
QueueKind = Literal[Purpose, "async_preview"]
FOREGROUND: tuple[Purpose, ...] = ("submission", "reference", "preview")
PRIORITIES: tuple[QueueKind, ...] = (*FOREGROUND, "async_preview")
WAIT_LIMITS = {"submission": 40, "reference": 20, "preview": 12, "async_preview": 55}
RESULT_TTL = 60
MAX_PENDING = 16
MAX_PREVIEWS = 8
DEFAULT_ASYNC_PREVIEWS = 24
MAX_RESULTS = 512


class QueueBusy(RuntimeError):
    pass


class JobExpired(RuntimeError):
    pass


@dataclass
class Job(Generic[T]):
    work: Callable[[], T]
    deadline: float
    scope: str | None
    request_id: UUID | None
    id: UUID = field(default_factory=uuid4)
    result: Future[T] = field(default_factory=Future)
    finished_at: float | None = None


class ExecutionQueue(Generic[T]):
    def __init__(self, async_preview_capacity: int = DEFAULT_ASYNC_PREVIEWS, worker_count: int = 1) -> None:
        if not 1 <= async_preview_capacity < MAX_RESULTS:
            raise ValueError(f"Async preview capacity must be between 1 and {MAX_RESULTS - 1}")
        if worker_count not in (1, 2):
            raise ValueError("Execution worker count must be 1 or 2")
        self._async_preview_capacity = async_preview_capacity
        self._ready = Condition()
        self._pending: dict[QueueKind, deque[Job[T]]] = {kind: deque() for kind in PRIORITIES}
        self._jobs: dict[UUID, Job[T]] = {}
        self._workers = tuple(
            Thread(target=self._consume, name=f"sandbox-execution-{number + 1}", daemon=True)
            for number in range(worker_count)
        )
        self._workers_started = False

    def enqueue(self, work: Callable[[], T], kind: QueueKind, *,
                scope: str | None = None, request_id: UUID | None = None) -> Job[T]:
        with self._ready:
            now = monotonic()
            self._prune(now)
            if scope and (replayed := self._in_scope(scope, request_id)) is not None:
                return replayed
            self._check_capacity(kind, scope)
            job = Job(work, now + WAIT_LIMITS[kind], scope, request_id)
            self._pending[kind].append(job)
            if scope:
                self._jobs[job.id] = job
            if not self._workers_started:
                for worker in self._workers:
                    worker.start()
                self._workers_started = True
            self._ready.notify()
            return job

    def get(self, job_id: UUID, scope: str) -> Job[T] | None:
        with self._ready:
            self._prune(monotonic())
            job = self._jobs.get(job_id)
            return job if job and job.scope == scope else None

    def _check_capacity(self, kind: QueueKind, scope: str | None) -> None:
        if scope and len(self._jobs) >= MAX_RESULTS:
            raise QueueBusy("Sandbox preview result capacity reached")
        if kind == "async_preview":
            if len(self._pending[kind]) >= self._async_preview_capacity:
                raise QueueBusy("Sandbox async preview queue is full")
            return
        if sum(len(self._pending[foreground]) for foreground in FOREGROUND) >= MAX_PENDING:
            # An already accepted submission takes precedence over a waiting preview.
            if kind != "submission" or not self._pending["preview"]:
                raise QueueBusy("Sandbox execution queue is full")
            self._expire(self._pending["preview"].pop(), monotonic())
        if kind == "preview" and len(self._pending[kind]) >= MAX_PREVIEWS:
            raise QueueBusy("Sandbox preview queue is full")

    def _in_scope(self, scope: str, request_id: UUID | None) -> Job[T] | None:
        # The first part identifies a session. Starting another turn does not bypass its limit.
        session = scope.partition(":")[0]
        for job in self._jobs.values():
            if job.scope == scope and request_id is not None and job.request_id == request_id:
                return job
            if job.scope and job.scope.partition(":")[0] == session and not job.result.done():
                raise QueueBusy("A preview is already active for this session")
        return None

    def _prune(self, now: float) -> None:
        for pending in self._pending.values():
            while pending and pending[0].deadline <= now:
                self._expire(pending.popleft(), now)
        for job_id, job in tuple(self._jobs.items()):
            if job.finished_at is not None and now - job.finished_at >= RESULT_TTL:
                del self._jobs[job_id]

    @staticmethod
    def _expire(job: Job[T], now: float) -> None:
        job.finished_at = now
        job.result.set_exception(JobExpired("Sandbox job expired before execution"))

    def _consume(self) -> None:
        while True:
            with self._ready:
                self._ready.wait_for(lambda: any(self._pending.values()))
                self._prune(monotonic())
                pending = next((self._pending[kind] for kind in PRIORITIES if self._pending[kind]), None)
                if pending is None:
                    continue
                job = pending.popleft()
                job.result.set_running_or_notify_cancel()
            try:
                job.result.set_result(job.work())
            except Exception as error:
                job.result.set_exception(error)
            finally:
                with self._ready:
                    job.finished_at = monotonic()
