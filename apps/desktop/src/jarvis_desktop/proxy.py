"""The proxy that is set in Windows, as far as JARVIS can use it.

The libraries for the web speak to HTTP proxies only. For any other they raise errors
that no caller expects: with a SOCKS proxy in Windows JARVIS did not even start. Like most
programs, it goes to the internet directly then.
"""

from __future__ import annotations

import logging
from urllib.parse import urlsplit
from urllib.request import getproxies, proxy_bypass

log = logging.getLogger(__name__)


def _http(url: str) -> bool:
    try:
        parts = urlsplit(url if "://" in url else f"http://{url}")
        return parts.scheme in ("http", "https") and bool(parts.hostname) and parts.port != 0
    except ValueError:  # not an address at all
        return False


def usable() -> bool:
    """For httpx's ``trust_env``: every proxy it would set up is one it knows."""
    found = getproxies()
    ok = all(_http(found[kind]) for kind in ("http", "https", "all") if found.get(kind))
    if not ok:
        log.info("the proxy in the settings is not an HTTP proxy; going without it")
    return ok


def proxy_for(url: str) -> str | None:
    """The HTTP proxy that leads to this address; None: go there directly."""
    found = getproxies()
    proxy = found.get("https") or found.get("all")
    if not url.startswith(("https://", "wss://")) or not proxy or not _http(proxy):
        return None
    if proxy_bypass(urlsplit(url).hostname or ""):
        return None
    return proxy if "://" in proxy else f"http://{proxy}"
