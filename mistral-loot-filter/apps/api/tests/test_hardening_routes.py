"""Tests for the API hardening: rate limiting, ownership, push validation."""

from types import SimpleNamespace

import pytest
from api.caller import caller_user_id, owns_execution
from api.rate_limit import RateLimiter
from api.routers.api.v1 import filters as filters_module
from api.routers.api.v1 import sync as sync_module
from fastapi.testclient import TestClient
from utils.mistral import CallerCredentials, install_caller_credentials
from worker.lootfilter.poe_sync import InMemoryTokenStore

from conftest import build_app


def _credentials() -> CallerCredentials:
    return CallerCredentials(server_url="https://gateway.test", token="tok-caller")


def _client(monkeypatch: pytest.MonkeyPatch, caller: str = "user-1") -> TestClient:
    install_caller_credentials(_credentials)
    app = build_app(serves=("/api/v1/filters", "/api/v1/sync"))
    app.dependency_overrides[caller_user_id] = lambda: caller
    return TestClient(app)


def test_owns_execution_fails_closed() -> None:
    assert owns_execution("user-1", "user-1")
    assert not owns_execution("user-2", "user-1")
    assert not owns_execution(None, "user-1")


def test_rate_limiter_window() -> None:
    limiter = RateLimiter(max_calls=2, window_seconds=60.0)
    assert limiter.allow("k", now=0.0)
    assert limiter.allow("k", now=1.0)
    assert not limiter.allow("k", now=2.0)
    assert limiter.allow("k", now=61.0)
    assert limiter.allow("other", now=2.0)


def test_rate_limiter_rejects_bad_config() -> None:
    with pytest.raises(ValueError):
        RateLimiter(max_calls=0, window_seconds=60.0)


def test_generate_is_rate_limited(monkeypatch: pytest.MonkeyPatch) -> None:
    async def fake_start(*args: object, **kwargs: object) -> SimpleNamespace:
        return SimpleNamespace(execution_id="exec-1", result=None)

    monkeypatch.setattr(filters_module, "start_workflow", fake_start)
    monkeypatch.setattr(filters_module, "_generate_limiter", RateLimiter(max_calls=1, window_seconds=600.0))
    client = _client(monkeypatch)
    first = client.post("/api/v1/filters", json={"build_text": "Class: Witch"})
    assert first.status_code == 200
    second = client.post("/api/v1/filters", json={"build_text": "Class: Witch"})
    assert second.status_code == 429


def _fake_execution_client(user_id: str | None) -> SimpleNamespace:
    async def get_execution(execution_id: str) -> SimpleNamespace:
        return SimpleNamespace(user_id=user_id, status="COMPLETED", result=None)

    return SimpleNamespace(
        workflows=SimpleNamespace(executions=SimpleNamespace(get_workflow_execution_async=get_execution))
    )


def test_status_refuses_another_users_run(monkeypatch: pytest.MonkeyPatch) -> None:
    async def fake_get_client() -> SimpleNamespace:
        return _fake_execution_client(user_id="user-2")

    monkeypatch.setattr(filters_module, "get_client", fake_get_client)
    client = _client(monkeypatch, caller="user-1")
    response = client.get("/api/v1/filters/exec-1")
    assert response.status_code == 403


def test_status_allows_the_owner(monkeypatch: pytest.MonkeyPatch) -> None:
    async def fake_get_client() -> SimpleNamespace:
        return _fake_execution_client(user_id="user-1")

    monkeypatch.setattr(filters_module, "get_client", fake_get_client)
    client = _client(monkeypatch, caller="user-1")
    response = client.get("/api/v1/filters/exec-1")
    assert response.status_code == 200
    assert response.json()["execution_id"] == "exec-1"


def test_push_rejects_an_invalid_filter_before_any_http(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sync_module.poe_env, "ggg_client_id", "client-1")
    monkeypatch.setattr(sync_module.poe_env, "ggg_client_secret", "secret-1")
    monkeypatch.setattr(sync_module.poe_env, "ggg_redirect_uri", "https://app.example.com/callback")
    store = InMemoryTokenStore()
    monkeypatch.setattr(sync_module, "_token_store", store)

    async def seed() -> None:
        await store.save("user-1", {"account": "poe-name", "tokens": {"access_token": "tok"}})

    import asyncio

    asyncio.run(seed())
    client = _client(monkeypatch, caller="user-1")
    response = client.post(
        "/api/v1/sync/poe/push",
        json={"filter_text": 'Show\n\tBaseType == "Chaos Orb"\n\tSetSparkles 1\n'},
    )
    assert response.status_code == 422
    assert "unknown action" in response.json()["detail"]


def test_push_uses_the_callers_own_tokens_only(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sync_module.poe_env, "ggg_client_id", "client-1")
    monkeypatch.setattr(sync_module.poe_env, "ggg_client_secret", "secret-1")
    monkeypatch.setattr(sync_module.poe_env, "ggg_redirect_uri", "https://app.example.com/callback")
    monkeypatch.setattr(sync_module, "_token_store", InMemoryTokenStore())
    client = _client(monkeypatch, caller="user-1")
    response = client.post(
        "/api/v1/sync/poe/push",
        json={"filter_text": 'Show\n\tBaseType == "Chaos Orb"\n'},
    )
    assert response.status_code == 401


def test_oauth_verifiers_expire(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sync_module.poe_env, "ggg_client_id", "client-1")
    monkeypatch.setattr(sync_module.poe_env, "ggg_client_secret", "secret-1")
    monkeypatch.setattr(sync_module.poe_env, "ggg_redirect_uri", "https://app.example.com/callback")
    client = _client(monkeypatch)
    response = client.get("/api/v1/sync/poe/authorize", follow_redirects=False)
    assert response.status_code == 307
    state = response.headers["location"].split("state=")[1].split("&")[0]
    assert state in sync_module._pending_verifiers

    sync_module._pending_verifiers[state] = ("verifier", 0.0)  # already expired
    callback = client.get(f"/api/v1/sync/poe/callback?code=abc&state={state}")
    assert callback.status_code == 400
    assert state not in sync_module._pending_verifiers
