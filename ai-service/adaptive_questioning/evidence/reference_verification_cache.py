"""Share successful reference-solution checks within one interview workflow."""

from collections import OrderedDict
from concurrent.futures import Future
from threading import Lock
from time import monotonic
from typing import Callable

from .telemetry import event

CACHE_TTL_SECONDS = 300
CACHE_MAX_ENTRIES = 256


class ReferenceVerificationCache:
    def __init__(self, clock=monotonic):
        self._clock = clock
        self._lock = Lock()
        self._verified: OrderedDict[bytes, float] = OrderedDict()
        self._pending: dict[bytes, Future[str]] = {}

    def get_or_verify(self, key: bytes, verify: Callable[[], str], *, language: str) -> str:
        """Return an empty string for a fully verified solution, or its validation error."""
        with self._lock:
            expires = self._verified.get(key)
            if expires is not None and self._clock() < expires:
                self._verified.move_to_end(key)
                event("coding.reference.cache_hit", language=language)
                return ""
            self._verified.pop(key, None)
            pending = self._pending.get(key)
            if pending is None:
                pending = self._pending[key] = Future()
                owner = True
            else:
                owner = False
        if not owner:
            event("coding.reference.joined", language=language)
            return pending.result()
        try:
            event("coding.reference.executed", language=language)
            reason = verify()
            if not reason:
                with self._lock:
                    self._verified[key] = self._clock() + CACHE_TTL_SECONDS
                    while len(self._verified) > CACHE_MAX_ENTRIES:
                        self._verified.popitem(last=False)
            pending.set_result(reason)
            return reason
        except BaseException as error:
            pending.set_exception(error)
            raise
        finally:
            with self._lock:
                self._pending.pop(key, None)
