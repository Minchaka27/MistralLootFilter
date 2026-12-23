"""Network fetching for the workflow activities.

All outbound HTTP lives here, never in workflow entrypoint code (the
determinism sandbox forbids it) and never in the pure domain modules. httpx is
imported inside the functions, not at module level: the sandbox re-imports
modules and rejects top-level HTTP client imports. poe.ninja asks clients to
identify themselves and to stay reasonable with volume: one descriptive
User-Agent, sequential requests, no polling loop here.
"""

import asyncio
import base64
import socket
from urllib.parse import urlparse

from .builds import extract_zip_content
from .models import GenerateFilterInput, PriceInfo
from .prices import (
    EXCHANGE_TYPES,
    POE_NINJA_ECONOMY_BASE,
    STASH_UNIQUE_TYPES,
    USER_AGENT,
    parse_exchange_overview,
    parse_leagues,
    parse_stash_item_overview,
)
from .urlguard import DEFAULT_BUILD_HOSTS, is_public_ip, validate_url

DEFAULT_PATCH_NOTES_URL = "https://www.pathofexile2.com/news"


async def _assert_public_host(url: str, allowed_hosts: tuple[str, ...] | None) -> None:
    """Resolve the URL's host and reject it if any address is not public.

    Runs before every fetch of a user-influenced URL. Known limitation: the
    check and the request are separate (DNS rebinding between the two is not
    defended here); pinning the connection to the validated address would need
    a custom transport.
    """
    host = urlparse(url).hostname
    if not host:
        raise ValueError("URL has no host")
    try:
        socket.inet_pton(socket.AF_INET, host)
        return  # an IP literal was already checked by validate_url
    except OSError:
        pass
    try:
        socket.inet_pton(socket.AF_INET6, host)
        return
    except OSError:
        pass
    loop = asyncio.get_running_loop()
    infos = await loop.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
    for info in infos:
        if not is_public_ip(str(info[4][0])):
            raise ValueError(f"host {host!r} resolves to a non-public address")


async def fetch_json(url: str, allowed_hosts: tuple[str, ...] | None = None) -> object:
    import httpx

    validate_url(url, allowed_hosts)
    await _assert_public_host(url, allowed_hosts)
    async with httpx.AsyncClient(
        timeout=httpx.Timeout(30.0, connect=10.0), follow_redirects=True
    ) as client:
        response = await client.get(url, headers={"User-Agent": USER_AGENT})
        response.raise_for_status()
        return response.json()


async def fetch_text(url: str, allowed_hosts: tuple[str, ...] | None = None) -> str:
    import httpx

    validate_url(url, allowed_hosts)
    await _assert_public_host(url, allowed_hosts)
    async with httpx.AsyncClient(
        timeout=httpx.Timeout(30.0, connect=10.0), follow_redirects=True
    ) as client:
        response = await client.get(url, headers={"User-Agent": USER_AGENT})
        response.raise_for_status()
        return response.text


async def fetch_build_raw(input: GenerateFilterInput) -> str:
    """Resolve the build input to raw text: zip export, then URL, then free text."""
    if input.build_zip_base64:
        return extract_zip_content(base64.b64decode(input.build_zip_base64))
    if input.build_url:
        return await fetch_text(input.build_url, allowed_hosts=DEFAULT_BUILD_HOSTS)
    if input.build_text:
        return input.build_text
    raise ValueError("no build input: provide a URL, a zip export or free text")


async def resolve_league(league: str) -> str:
    """Empty league means 'current challenge league' (first entry of the list)."""
    if league:
        return league
    leagues = parse_leagues(await fetch_json(f"{POE_NINJA_ECONOMY_BASE}/leagues"))
    if not leagues:
        raise ValueError("poe.ninja returned no economy leagues")
    return leagues[0]


async def fetch_all_prices(league: str) -> tuple[list[PriceInfo], list[str]]:
    """Fetch currency and unique prices for a league, in chaos orbs.

    Returns the prices and non-fatal warnings (one market down must not kill
    the whole generation).
    """
    import httpx

    warnings: list[str] = []
    resolved = await resolve_league(league)
    prices: list[PriceInfo] = []
    chaos_rate = 1.0
    for index, category in enumerate(EXCHANGE_TYPES):
        url = f"{POE_NINJA_ECONOMY_BASE}/exchange/current/overview?league={resolved}&type={category}"
        try:
            data = await fetch_json(url)
        except (httpx.HTTPError, ValueError) as error:
            warnings.append(f"exchange overview {category} failed: {error}")
            continue
        parsed, rate = parse_exchange_overview(data, league=resolved)
        prices.extend(parsed)
        if index == 0:
            chaos_rate = rate
    for category in STASH_UNIQUE_TYPES:
        url = f"{POE_NINJA_ECONOMY_BASE}/stash/current/item/overview?league={resolved}&type={category}"
        try:
            data = await fetch_json(url)
        except (httpx.HTTPError, ValueError) as error:
            warnings.append(f"stash overview {category} failed: {error}")
            continue
        prices.extend(parse_stash_item_overview(data, league=resolved, chaos_rate=chaos_rate))
    if not prices:
        warnings.append("no prices could be fetched; the high-value invariant is vacuous")
    return prices, warnings
