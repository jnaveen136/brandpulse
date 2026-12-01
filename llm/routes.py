"""FastAPI routes for the Q&A layer: /api/ask, /api/ask/explain, /api/ask/status."""
from __future__ import annotations

import os
import threading
import time
from collections import deque

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from kpi import time_intel as T
from pipeline.schema import CORE_BRANDS

class RateLimiter:
    """Sliding one-hour window, in memory (one server process).

    On a public deployment the Ask endpoints spend the owner's LLM quota, so each client IP and the
    server as a whole get an hourly cap. Limits come from ASK_LIMIT_PER_IP_PER_HOUR and
    ASK_LIMIT_PER_HOUR; unset or 0 = no limit (local development)."""

    def __init__(self, per_ip: int, total: int, window: float = 3600.0):
        self.per_ip, self.total, self.window = per_ip, total, window
        self.hits: dict[str, deque] = {}
        self.all: deque = deque()
        self.lock = threading.Lock()

    def _trim(self, q: deque, now: float) -> None:
        while q and now - q[0] > self.window:
            q.popleft()

    def check(self, ip: str, now: float | None = None) -> None:
        now = time.monotonic() if now is None else now
        with self.lock:
            self._trim(self.all, now)
            q = self.hits.setdefault(ip, deque())
            self._trim(q, now)
            if self.total and len(self.all) >= self.total:
                raise HTTPException(429, "The assistant has reached its hourly limit. Please try again later.")
            if self.per_ip and len(q) >= self.per_ip:
                raise HTTPException(429, f"You've asked {self.per_ip} questions in the last hour. Please try again later.")
            q.append(now)
            self.all.append(now)
            if len(self.hits) > 10_000:  # forget idle clients
                for k in [k for k, v in self.hits.items() if not v]:
                    del self.hits[k]


def _env_int(name: str) -> int:
    try:
        return max(int(os.environ.get(name, "0")), 0)
    except ValueError:
        return 0


limiter = RateLimiter(_env_int("ASK_LIMIT_PER_IP_PER_HOUR"), _env_int("ASK_LIMIT_PER_HOUR"))


def client_ip(request: Request) -> str:
    # Behind Render's proxy uvicorn runs with --proxy-headers, so request.client is the real client.
    return request.client.host if request.client else "unknown"


def rate_limited(request: Request) -> None:
    limiter.check(client_ip(request))


router = APIRouter(prefix="/api/ask", tags=["ask"])
_assistant = None
_lock = threading.Lock()


def assistant():
    """One assistant per server. The page fires /status and /ask together; the lock stops both
    requests from building their own copy (and downloading the embedding model twice)."""
    global _assistant
    if _assistant is None:
        with _lock:
            if _assistant is None:
                from api.main import svc  # share the API's engine and caches
                from .assistant import Assistant
                _assistant = Assistant(svc())
    return _assistant


class Question(BaseModel):
    question: str = Field(..., min_length=2, max_length=500)
    brand: str = "Dettol"
    period: str = "YTD"
    mode: str = "yoy"
    history: list[dict] = []


def _check(brand: str, period: str, mode: str):
    if brand not in CORE_BRANDS:
        raise HTTPException(400, f"brand must be one of {CORE_BRANDS}")
    if period.upper() not in T.PRESETS:
        raise HTTPException(400, f"period must be one of {list(T.PRESETS)}")
    if mode not in ("yoy", "previous"):
        raise HTTPException(400, "mode must be yoy or previous")


@router.get("/status")
def status():
    return assistant().status()


@router.post("", dependencies=[Depends(rate_limited)])
def ask(q: Question):
    _check(q.brand, q.period, q.mode)
    return assistant().ask(q.question, q.brand, q.period.upper(), q.mode, q.history)


@router.post("/explain", dependencies=[Depends(rate_limited)])
def explain(brand: str, period: str = "MTD", mode: str = "yoy", subcategory: str | None = None):
    _check(brand, period, mode)
    return assistant().explain(brand, period.upper(), mode, subcategory or None)
