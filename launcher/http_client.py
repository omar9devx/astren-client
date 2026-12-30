"""Modern HTTP client wrapper preferring niquests (HTTP/2 + HTTP/3) with requests fallback."""
from __future__ import annotations

from typing import Any

try:
    import niquests as http_mod  # type: ignore[import-not-found]
    from niquests.adapters import HTTPAdapter  # type: ignore[import-not-found]
    HTTP_BACKEND = "niquests"
except ImportError:
    import requests as http_mod
    from requests.adapters import HTTPAdapter
    HTTP_BACKEND = "requests"

try:
    from urllib3.util.retry import Retry
except ImportError:  # pragma: no cover
    Retry = None  # type: ignore[assignment]


def create_session(
    *,
    pool_connections: int = 32,
    pool_maxsize: int = 64,
    retries: int = 2,
    backoff_factor: float = 0.3,
    headers: dict[str, str] | None = None,
) -> Any:
    """Create a pooled HTTP session (HTTP/2 & HTTP/3 via niquests, or HTTP/1.1 via requests)."""
    session = http_mod.Session()
    if HTTP_BACKEND == "niquests":
        try:
            adapter = HTTPAdapter(
                pool_connections=pool_connections,
                pool_maxsize=pool_maxsize,
                max_retries=retries,
            )
            session.mount("https://", adapter)
            session.mount("http://", adapter)
        except TypeError:
            pass
    else:
        retry_cfg = (
            Retry(total=retries, backoff_factor=backoff_factor, status_forcelist=(429, 500, 502, 503, 504))
            if Retry is not None
            else retries
        )
        adapter = HTTPAdapter(pool_connections=pool_connections, pool_maxsize=pool_maxsize, max_retries=retry_cfg)
        session.mount("https://", adapter)
        session.mount("http://", adapter)
    if headers:
        session.headers.update(headers)
    return session
