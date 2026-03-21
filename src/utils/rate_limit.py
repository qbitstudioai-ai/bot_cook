from __future__ import annotations

import asyncio
import time
from collections import defaultdict, deque


class SlidingWindowLimiter:
    def __init__(self, max_events: int, window_seconds: float) -> None:
        self.max_events = max_events
        self.window_seconds = window_seconds
        self._lock = asyncio.Lock()
        self._events: dict[int, deque[float]] = defaultdict(deque)

    async def check(self, key: int, *, max_events: int | None = None) -> bool:
        """max_events переопределяет лимит на этот вызов (атомарно внутри lock — без гонок между пользователями)."""
        async with self._lock:
            limit = self.max_events if max_events is None else max(1, int(max_events))
            now = time.monotonic()
            q = self._events[key]
            while q and now - q[0] > self.window_seconds:
                q.popleft()
            if len(q) >= limit:
                return False
            q.append(now)
            return True
