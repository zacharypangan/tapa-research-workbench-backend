"""Process-local accounting to keep loopback health probes out of model batches."""
from __future__ import annotations

from contextlib import contextmanager
from ipaddress import ip_address
from threading import Lock
from urllib.parse import urlsplit

_lock = Lock()
_active: dict[tuple[str, str, int], int] = {}


def _loopback_origin(base_url):
    if not isinstance(base_url, str):
        return None
    try:
        url = urlsplit(base_url)
        if url.scheme not in {"http", "https"} or url.username or url.password or not url.hostname:
            return None
        host = url.hostname.lower()
        if host != "localhost" and not ip_address(host).is_loopback:
            return None
        return url.scheme, host, url.port or (443 if url.scheme == "https" else 80)
    except ValueError:
        return None


def is_loopback(base_url) -> bool:
    return _loopback_origin(base_url) is not None


def is_active(base_url) -> bool:
    origin = _loopback_origin(base_url)
    with _lock:
        return origin is not None and _active.get(origin, 0) > 0


@contextmanager
def inference_activity(base_url):
    """Track nested batches without loading a model or blocking other tasks.

    This coordinates one backend process only. Remote model servers retain their
    existing readiness behavior; their queues may be shared by other clients.
    """
    origin = _loopback_origin(base_url)
    if origin is None:
        yield
        return
    with _lock:
        _active[origin] = _active.get(origin, 0) + 1
    try:
        yield
    finally:
        with _lock:
            remaining = _active[origin] - 1
            if remaining:
                _active[origin] = remaining
            else:
                del _active[origin]
