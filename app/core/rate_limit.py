"""Lightweight per-IP sliding-window rate limiter for public ordering endpoints.

Note: For multi-worker production deployments, replace or front this with
Redis-backed rate limiting (e.g., slowapi + Redis) or Cloudflare/Render edge rules.
"""

import threading
import time
from collections import defaultdict, deque

from fastapi import HTTPException, Request, status


class SlidingWindowRateLimiter:
    """Thread-safe in-memory sliding-window rate limiter."""

    def __init__(self, max_requests: int = 30, window_seconds: int = 60) -> None:
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def check(self, key: str) -> None:
        now = time.monotonic()
        cutoff = now - self.window_seconds
        with self._lock:
            q = self._hits[key]
            while q and q[0] <= cutoff:
                q.popleft()
            if len(q) >= self.max_requests:
                raise HTTPException(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    detail="Too many requests. Please try again shortly.",
                )
            q.append(now)


order_rate_limiter = SlidingWindowRateLimiter(max_requests=30, window_seconds=60)


def rate_limit_orders(request: Request) -> None:
    """FastAPI dependency enforcing rate limits on public order endpoints."""
    settings = getattr(request.app.state, "settings", None)
    if settings and settings.APP_ENV == "test":
        return
    client_ip = request.client.host if request.client else "unknown"
    order_rate_limiter.check(client_ip)
