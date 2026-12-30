"""UK time for the robot. Its own clock ran 8 minutes slow in November and shows UTC+8, so its day ends at 16:00 in Durham:
the difference is learned from the date that web servers send with every reply. Recordings and logs use this time too."""

from __future__ import annotations

import calendar
import logging
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta
from email.utils import parsedate_to_datetime
from typing import Optional

log = logging.getLogger(__name__)

offset_s = 0.0   # right time minus this computer's clock
known = False    # has a server told us yet?


def learn(date_header: Optional[str]) -> None:
    """``Date`` of an HTTP reply (whole seconds)."""
    global offset_s, known
    try:
        server = calendar.timegm(parsedate_to_datetime(date_header or "").utctimetuple())
    except (TypeError, ValueError, IndexError):
        return
    diff = server + 0.5 - time.time()
    if not known and abs(diff) > 30:
        log.warning("this computer's clock is %.0f s %s: using the time from the internet", abs(diff), "slow" if diff > 0 else "fast")
    offset_s, known = (diff if abs(diff) > 2 else 0.0), True


def sync(url: str = "https://openrouter.ai/", timeout: float = 8.0) -> bool:
    try:
        with urllib.request.urlopen(urllib.request.Request(url, method="HEAD"), timeout=timeout) as reply:
            learn(reply.headers.get("Date"))
    except urllib.error.HTTPError as exc:
        learn(exc.headers.get("Date"))
    except OSError as exc:
        log.info("time from the internet not available: %s", exc)
    return known


def _last_sunday(year: int, month: int) -> datetime:
    last = datetime(year, month, 31, 1)   # March and October have 31 days; the clocks change at 01:00 UTC
    return last - timedelta(days=(last.weekday() + 1) % 7)


def uk(utc: datetime) -> datetime:
    summer = _last_sunday(utc.year, 3) <= utc < _last_sunday(utc.year, 10)
    return utc + timedelta(hours=1 if summer else 0)


def uk_now() -> datetime:
    return uk(datetime(1970, 1, 1) + timedelta(seconds=time.time() + offset_s))


def log_time(seconds: Optional[float] = None) -> time.struct_time:
    """For ``logging``: the time on the wall in Durham. The robot is set to UTC+8."""
    at = time.time() if seconds is None else seconds
    return uk(datetime(1970, 1, 1) + timedelta(seconds=at + offset_s)).timetuple()
