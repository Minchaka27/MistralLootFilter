"""URL validation against SSRF (pure functions; DNS resolution lives in fetch.py).

Every server-side fetch of a user-supplied URL goes through here first:
https only, an optional host allowlist, and rejection of non-public address
literals. Hostnames are additionally resolved and checked in fetch.py before
the request is made.
"""

import ipaddress
from urllib.parse import urlparse

# Hosts a build URL may point at (exact match or subdomain). The zip export and
# free text inputs need no URL at all, so this list stays short on purpose.
DEFAULT_BUILD_HOSTS: tuple[str, ...] = (
    "poeplanner.com",
    "maxroll.gg",
    "poe.ninja",
    "pathofexile.com",
    "pathofexile2.com",
    "poe2db.tw",
    "github.com",
)


def is_public_ip(address: str) -> bool:
    """False for private, loopback, link-local, reserved, multicast or unspecified IPs."""
    try:
        ip = ipaddress.ip_address(address)
    except ValueError:
        return False
    return not (
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_reserved
        or ip.is_multicast
        or ip.is_unspecified
    )


def host_allowed(host: str, allowed_hosts: tuple[str, ...] | None) -> bool:
    if allowed_hosts is None:
        return True
    host = host.lower()
    return any(host == domain or host.endswith("." + domain) for domain in allowed_hosts)


def validate_url(url: str, allowed_hosts: tuple[str, ...] | None = None) -> str:
    """Validate a fetch URL. Returns the normalized URL or raises ValueError.

    IP literals are checked here; hostnames are resolved and checked by the
    caller (fetch.py) before the request, which this function cannot do purely.
    """
    parsed = urlparse(url)
    if parsed.scheme != "https":
        raise ValueError(f"only https URLs can be fetched, got {parsed.scheme!r}")
    host = parsed.hostname
    if not host:
        raise ValueError("URL has no host")
    if not host_allowed(host, allowed_hosts):
        raise ValueError(f"host {host!r} is not in the allowlist")
    try:
        ipaddress.ip_address(host)
    except ValueError:
        return url  # a hostname: DNS check happens in fetch.py
    if not is_public_ip(host):
        raise ValueError(f"host {host!r} is not a public address")
    return url
