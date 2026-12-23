"""PoE account sync routes, mounted at /api/v1/sync.

Config-gated: until the GGG developer application is registered and
GGG_CLIENT_ID / GGG_CLIENT_SECRET / GGG_REDIRECT_URI are set, every route
answers 501. Token storage is the in-memory dev store; the Postgres-backed
store is the next increment before sync is offered to players.
"""

import secrets
from typing import Annotated

import httpx
from env.poe import env as poe_env
from fastapi import APIRouter, HTTPException, Query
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

router = APIRouter(tags=["sync"])

_token_store = InMemoryTokenStore()
_pending_verifiers: dict[str, str] = {}

_SYNC_SCOPES = "account:item_filter account:profile"


class PushRequest(BaseModel):
    account: str
    filter_name: str = "MistralLootFilter"
    filter_text: str


class PushResponse(BaseModel):
    status: str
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


@router.get("/poe/authorize", operation_id="poe_authorize", summary="Start the PoE OAuth flow")
async def authorize() -> RedirectResponse:
    client_id, _secret, redirect_uri = _require_configured()
    state = secrets.token_urlsafe(16)
    verifier, challenge = generate_pkce_pair()
    _pending_verifiers[state] = verifier
    url = build_authorize_url(client_id, redirect_uri, state, challenge, scope=_SYNC_SCOPES)
    return RedirectResponse(url)


@router.get("/poe/callback", operation_id="poe_callback", summary="Complete the PoE OAuth flow")
async def callback(
    code: Annotated[str, Query(min_length=1)],
    state: Annotated[str, Query(min_length=1)],
) -> dict[str, str]:
    client_id, client_secret, redirect_uri = _require_configured()
    verifier = _pending_verifiers.pop(state, None)
    if verifier is None:
        raise HTTPException(status_code=400, detail="unknown or expired OAuth state")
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
    await _token_store.save(account, tokens)
    return {"status": "connected", "account": account}


@router.post("/poe/push", operation_id="poe_push", summary="Create the filter on the PoE account")
async def push(request: PushRequest) -> PushResponse:
    _require_configured()
    tokens = await _token_store.load(request.account)
    if tokens is None:
        raise HTTPException(status_code=401, detail="account not connected; run the OAuth flow first")
    access_token = tokens.get("access_token")
    if not isinstance(access_token, str):
        raise HTTPException(status_code=401, detail="stored tokens carry no access_token")
    url, headers = create_filter_request(access_token)
    payload = create_filter_payload(request.filter_name, request.filter_text)
    async with httpx.AsyncClient(timeout=httpx.Timeout(30.0)) as client:
        response = await client.post(url, headers=headers, json=payload)
    if response.status_code >= 400:
        raise HTTPException(status_code=502, detail=f"GGG refused the filter: {response.text[:300]}")
    body = response.json()
    filter_id = body.get("filter", {}).get("id") if isinstance(body, dict) else None
    return PushResponse(status="created", filter_id=str(filter_id) if filter_id else None)
