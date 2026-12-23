import base64
import hashlib
from urllib.parse import parse_qs, urlparse

import pytest

from worker.lootfilter.poe_sync import (
    GGG_API_BASE,
    InMemoryTokenStore,
    build_authorize_url,
    create_filter_payload,
    create_filter_request,
    generate_pkce_pair,
    token_exchange_payload,
)


def test_pkce_pair_is_s256() -> None:
    verifier, challenge = generate_pkce_pair()
    expected = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    assert challenge == expected
    assert len(verifier) >= 43


def test_authorize_url_carries_oauth_params() -> None:
    url = build_authorize_url("client-1", "https://app.example.com/callback", "state-1", "challenge-1")
    query = parse_qs(urlparse(url).query)
    assert query["client_id"] == ["client-1"]
    assert query["response_type"] == ["code"]
    assert query["scope"] == ["account:item_filter"]
    assert query["state"] == ["state-1"]
    assert query["redirect_uri"] == ["https://app.example.com/callback"]
    assert query["code_challenge"] == ["challenge-1"]
    assert query["code_challenge_method"] == ["S256"]


def test_authorize_url_accepts_extra_scopes() -> None:
    url = build_authorize_url("c", "https://x.example.com", "s", "ch", scope="account:item_filter account:profile")
    assert parse_qs(urlparse(url).query)["scope"] == ["account:item_filter account:profile"]


def test_token_exchange_payload() -> None:
    payload = token_exchange_payload("code-1", "client-1", "secret-1", "https://app.example.com/cb", "verifier-1")
    assert payload["grant_type"] == "authorization_code"
    assert payload["code"] == "code-1"
    assert payload["client_secret"] == "secret-1"
    assert payload["code_verifier"] == "verifier-1"


def test_create_filter_payload_targets_poe2() -> None:
    payload = create_filter_payload("MyFilter", "Show\n\tBaseType == \"Chaos Orb\"\n")
    assert payload["realm"] == "poe2"
    assert payload["public"] is False
    assert payload["filter_name"] == "MyFilter"
    assert "Chaos Orb" in str(payload["filter"])


def test_create_filter_request() -> None:
    url, headers = create_filter_request("token-1")
    assert url == f"{GGG_API_BASE}/item-filter?validate=true"
    assert headers["Authorization"] == "Bearer token-1"
    assert headers["Content-Type"] == "application/json"


async def test_in_memory_token_store_round_trip() -> None:
    store = InMemoryTokenStore()
    assert await store.load("account-1") is None
    await store.save("account-1", {"access_token": "token-1"})
    assert await store.load("account-1") == {"access_token": "token-1"}
