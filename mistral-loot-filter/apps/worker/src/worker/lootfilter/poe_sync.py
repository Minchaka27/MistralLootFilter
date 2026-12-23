"""Path of Exile account sync: OAuth 2.1 + PKCE and the item filter API.

Pure request builders and the token store seam; the HTTP calls happen in the
API routes. Reference: https://www.pathofexile.com/developer/docs (authorization
and "Account Item Filters" sections). The sync scope is ``account:item_filter``
on a confidential client, authorization-code grant with PKCE.
"""

import base64
import hashlib
import secrets
from typing import Protocol
from urllib.parse import urlencode

GGG_AUTHORIZE_URL = "https://www.pathofexile.com/oauth/authorize"
GGG_TOKEN_URL = "https://www.pathofexile.com/oauth/token"
GGG_API_BASE = "https://api.pathofexile.com"
ITEM_FILTER_SCOPE = "account:item_filter"
POE2_REALM = "poe2"


def _base64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def generate_pkce_pair() -> tuple[str, str]:
    """A (code_verifier, code_challenge) pair, S256 method per RFC 7636."""
    verifier = _base64url(secrets.token_bytes(32))
    challenge = _base64url(hashlib.sha256(verifier.encode("ascii")).digest())
    return verifier, challenge


def build_authorize_url(
    client_id: str,
    redirect_uri: str,
    state: str,
    code_challenge: str,
    scope: str = ITEM_FILTER_SCOPE,
) -> str:
    query = urlencode(
        {
            "client_id": client_id,
            "response_type": "code",
            "scope": scope,
            "state": state,
            "redirect_uri": redirect_uri,
            "code_challenge": code_challenge,
            "code_challenge_method": "S256",
        }
    )
    return f"{GGG_AUTHORIZE_URL}?{query}"


def token_exchange_payload(
    code: str,
    client_id: str,
    client_secret: str,
    redirect_uri: str,
    code_verifier: str,
) -> dict[str, str]:
    """Form body for POST /oauth/token (authorization_code grant)."""
    return {
        "grant_type": "authorization_code",
        "code": code,
        "client_id": client_id,
        "client_secret": client_secret,
        "redirect_uri": redirect_uri,
        "code_verifier": code_verifier,
    }


def create_filter_payload(
    filter_name: str,
    filter_text: str,
    description: str = "",
    version: str = "1",
) -> dict[str, object]:
    """JSON body for POST /item-filter (create)."""
    return {
        "filter_name": filter_name,
        "realm": POE2_REALM,
        "description": description,
        "version": version,
        "public": False,
        "filter": filter_text,
    }


def create_filter_request(access_token: str) -> tuple[str, dict[str, str]]:
    """URL and headers for POST /item-filter?validate=true."""
    return (
        f"{GGG_API_BASE}/item-filter?validate=true",
        {
            "Authorization": f"Bearer {access_token}",
            "Content-Type": "application/json",
        },
    )


class TokenStore(Protocol):
    """Where OAuth tokens live. The Postgres-backed store is the next increment.

    Tokens are credentials: never log them, never put them in activity
    inputs or outputs, never commit them.
    """

    async def save(self, account_key: str, tokens: dict[str, object]) -> None: ...

    async def load(self, account_key: str) -> dict[str, object] | None: ...


class InMemoryTokenStore:
    """Development-only store: single process, lost on restart.

    Fine behind `mistral dev`; a deployed multi-replica app needs the
    Postgres-backed store before sync is offered to players.
    """

    def __init__(self) -> None:
        self._tokens: dict[str, dict[str, object]] = {}

    async def save(self, account_key: str, tokens: dict[str, object]) -> None:
        self._tokens[account_key] = dict(tokens)

    async def load(self, account_key: str) -> dict[str, object] | None:
        tokens = self._tokens.get(account_key)
        return dict(tokens) if tokens else None
