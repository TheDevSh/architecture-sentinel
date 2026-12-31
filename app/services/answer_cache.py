"""Remembers AI answers, and tracks which ones a request reused."""

import hashlib
from collections import OrderedDict
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from datetime import UTC, datetime
from threading import Lock
from typing import Any

from langchain_core.caches import RETURN_VAL_TYPE, BaseCache

MAX_ANSWERS = 64  # About ten full reviews.


@dataclass
class AnswerLog:
    """What one request asked. Specialists run in threads that share this object."""

    fresh: bool = False
    # One entry per AI answer: when it was first given if reused, or None if new.
    answers: list[datetime | None] = field(default_factory=list)

    @property
    def reused(self) -> int:
        return sum(answered_at is not None for answered_at in self.answers)

    @property
    def reused_from(self) -> datetime | None:
        """When the oldest reused answer was given."""
        return min((at for at in self.answers if at is not None), default=None)


_current_log: ContextVar[AnswerLog | None] = ContextVar("answer_log", default=None)


@contextmanager
def track_answers(fresh: bool = False) -> Iterator[AnswerLog]:
    """Record the AI answers used in this block. With fresh, never reuse one."""
    log = AnswerLog(fresh=fresh)
    token = _current_log.set(log)
    try:
        yield log
    finally:
        _current_log.reset(token)


class AnswerCache(BaseCache):
    """Keeps recent answers in memory only. The oldest is dropped first."""

    def __init__(self, max_answers: int = MAX_ANSWERS) -> None:
        self._answers: OrderedDict[str, tuple[datetime, RETURN_VAL_TYPE]] = OrderedDict()
        self._max_answers = max_answers
        self._lock = Lock()

    def lookup(self, prompt: str, llm_string: str) -> RETURN_VAL_TYPE | None:
        log = _current_log.get()
        with self._lock:
            found = None
            if log is None or not log.fresh:
                found = self._answers.get(_key(prompt, llm_string))
            if log is not None:
                log.answers.append(found[0] if found else None)
        return found[1] if found else None

    def update(self, prompt: str, llm_string: str, return_val: RETURN_VAL_TYPE) -> None:
        key = _key(prompt, llm_string)
        with self._lock:
            self._answers.pop(key, None)
            self._answers[key] = (datetime.now(UTC), return_val)
            if len(self._answers) > self._max_answers:
                self._answers.popitem(last=False)

    def clear(self, **_kwargs: Any) -> None:
        with self._lock:
            self._answers.clear()


def _key(prompt: str, llm_string: str) -> str:
    # Prompts can hold whole images, so keep only a hash.
    return hashlib.sha256(f"{llm_string}\0{prompt}".encode()).hexdigest()
