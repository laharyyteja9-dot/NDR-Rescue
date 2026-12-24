"""One place to ask the time, so tests and evals can freeze it."""
import time
from datetime import datetime
from zoneinfo import ZoneInfo

IST = ZoneInfo("Asia/Kolkata")
_frozen = None


def freeze(dt=None):
    global _frozen
    _frozen = dt


def now_ist() -> datetime:
    return _frozen or datetime.now(IST)


def ts() -> float:
    return _frozen.timestamp() if _frozen else time.time()
