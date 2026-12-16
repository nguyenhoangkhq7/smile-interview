"""Count actual model dispatches, including retries, across all workers in one CLI run."""
from threading import Lock


class BudgetExhausted(RuntimeError):
    pass


class RequestBudget:
    def __init__(self, limit: int | None):
        if limit is not None and limit < 0:
            raise ValueError("max-requests must be non-negative")
        self.limit = limit
        self.used = 0
        self._blocked = set()
        self._lock = Lock()

    def reserve(self, case_id: str = "") -> None:
        if self.limit is None:
            return
        with self._lock:
            if self.used >= self.limit:
                self._blocked.add(case_id)
                raise BudgetExhausted("Model request budget exhausted")
            self.used += 1

    def interrupted(self, case_id: str) -> bool:
        with self._lock:
            return case_id in self._blocked

    @property
    def exhausted(self) -> bool:
        with self._lock:
            return self.limit is not None and self.used >= self.limit
