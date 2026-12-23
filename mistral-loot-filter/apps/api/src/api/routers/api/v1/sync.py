"""PoE account sync routes, mounted at /api/v1/sync.

Config-gated: until the GGG developer application is registered and
GGG_CLIENT_ID / GGG_CLIENT_SECRET / GGG_REDIRECT_URI are set, every route
answers 501.

OAuth state and tokens are held in memory, keyed by the caller's user id so one
user can never push to another user's PoE account. Both stores are
development-grade: the verifier dict expires entries after ten minutes but a
multi-replica deployment can land the callback on a different replica, and the
token store is lost on restart. The Postgres-backed store is the next increment
before sync is offered to players.
"""

import secrets
import time
from typing import Annotated

import httpx
from api.caller import caller_user_id
from env.poe import env as poe_env
from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import RedirectResponse
from pydantic import BaseModel
from worker.lootfilter.poe_sync import (
    GGG_API_BASE,
    GGG_TOKEN_URL,
    InMemoryTokenStore,
    build_authorize_url,
    create_filter_payload,
    create_filter_request,
    generate_pkce_pair,
    token_exchange_payload,
)
from worker.lootfilter.validate import validate_filter_text

router = APIRouter(tags=["sync"])

_token_store = InMemoryTokenStore()
_pending_verifiers: dict[str, tuple[str, float]] = {}

_VERIFIER_TTL_SECONDS = 600.0
_MAX_PENDING_VERIFIERS = 1000
_SYNC_SCOPES = "account:item_filter account:profile"

CallerId = Annotated[str, Depends(caller_user_id)]


class PushRequest(BaseModel):
    filter_name: str = "MistralLootFilter"
    filter_text: str


class PushResponse(BaseModel):
    status: str
    account: str
    filter_id: str | None = None


def _require_configured() -> tuple[str, str, str]:
    client_id, client_secret, redirect_uri = (
        poe_env.ggg_client_id,
        poe_env.ggg_client_secret,
        poe_env.ggg_redirect_uri,
    )
    if not (client_id and client_secret and redirect_uri):
        raise HTTPException(
            status_code=501,
            detail=(
                "PoE account sync is not configured: register the developer app with Grinding "
                "Gear Games and set GGG_CLIENT_ID, GGG_CLIENT_SECRET and GGG_REDIRECT_URI."
            ),
        )
    return client_id, client_secret, redirect_uri


def _purge_expired_verifiers(now: float) -> None:
    expired = [state for state, (_, expires) in _pending_verifiers.items() if expires <= now]
    for state in expired:
        del _pending_verifiers[state]


@router.get("/poe/authorize", operation_id="poe_authorize", summary="Start the PoE OAuth flow")
async def authorize() -> RedirectResponse:
    client_id, _secret, redirect_uri = _require_configured()
    now = time.monotonic()
    _purge_expired_verifiers(now)
    if len(_pending_verifiers) >= _MAX_PENDING_VERIFIERS:
        raise HTTPException(status_code=429, detail="too many OAuth flows in flight; retry shortly")
    state = secrets.token_urlsafe(16)
    verifier, challenge = generate_pkce_pair()
    _pending_verifiers[state] = (verifier, now + _VERIFIER_TTL_SECONDS)
    url = build_authorize_url(client_id, redirect_uri, state, challenge, scope=_SYNC_SCOPES)
    return RedirectResponse(url)


@router.get("/poe/callback", operation_id="poe_callback", summary="Complete the PoE OAuth flow")
async def callback(
    code: Annotated[str, Query(min_length=1)],
    state: Annotated[str, Query(min_length=1)],
    caller_id: CallerId,
) -> dict[str, str]:
    client_id, client_secret, redirect_uri = _require_configured()
    pending = _pending_verifiers.pop(state, None)
    if pending is None or pending[1] <= time.monotonic():
        raise HTTPException(status_code=400, detail="unknown or expired OAuth state")
    verifier = pending[0]
    async with httpx.AsyncClient(timeout=httpx.Timeout(30.0)) as client:
        token_response = await client.post(
            GGG_TOKEN_URL,
            data=token_exchange_payload(code, client_id, client_secret, redirect_uri, verifier),
        )
        token_response.raise_for_status()
        tokens = token_response.json()
        access_token = tokens.get("access_token")
        if not isinstance(access_token, str):
            raise HTTPException(status_code=502, detail="GGG token response carries no access_token")
        profile_response = await client.get(
            f"{GGG_API_BASE}/profile", headers={"Authorization": f"Bearer {access_token}"}
        )
        profile_response.raise_for_status()
        account = str(profile_response.json().get("name") or "unknown")
    await _token_store.save(caller_id, {"account": account, "tokens": tokens})
    return {"status": "connected", "account": account}


@router.post("/poe/push", operation_id="poe_push", summary="Create the filter on the PoE account")
async def push(request: PushRequest, caller_id: CallerId) -> PushResponse:
    _require_configured()
    stored = await _token_store.load(caller_id)
    if stored is None:
        raise HTTPException(status_code=401, detail="account not connected; run the OAuth flow first")
    tokens = stored.get("tokens")
    access_token = tokens.get("access_token") if isinstance(tokens, dict) else None
    if not isinstance(access_token, str):
        raise HTTPException(status_code=401, detail="stored tokens carry no access_token")
    account = str(stored.get("account") or "unknown")

    issues = validate_filter_text(request.filter_text)
    errors = [issue for issue in issues if issue.severity == "error"]
    if errors:
        raise HTTPException(
            status_code=422,
            detail="the filter is not valid: " + "; ".join(issue.message for issue in errors[:5]),
        )

    url, headers = create_filter_request(access_token)
    payload = create_filter_payload(request.filter_name, request.filter_text)
    async with httpx.AsyncClient(timeout=httpx.Timeout(30.0)) as client:
        response = await client.post(url, headers=headers, json=payload)
    if response.status_code >= 400:
        raise HTTPException(status_code=502, detail=f"GGG refused the filter: {response.text[:300]}")
    body = response.json()
    filter_id = body.get("filter", {}).get("id") if isinstance(body, dict) else None
    return PushResponse(
        status="created",
        account=account,
        filter_id=str(filter_id) if filter_id else None,
    )
