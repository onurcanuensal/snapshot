import hashlib
import secrets
import time
from collections import defaultdict, deque


def new_token():
    return secrets.token_urlsafe(32)


def digest(token):
    return hashlib.sha256(token.encode()).hexdigest()


# shortcut: counts live in this process; use Redis or the database once there are several workers.
_hits = defaultdict(deque)


def allow(key, limit, seconds):
    now = time.monotonic()
    if len(_hits) > 10_000:  # bound memory: forget keys idle for more than an hour
        for old in [k for k, v in _hits.items() if not v or v[-1] < now - 3600]:
            del _hits[old]
    hits = _hits[key]
    while hits and hits[0] <= now - seconds:
        hits.popleft()
    if len(hits) >= limit:
        return False
    hits.append(now)
    return True
