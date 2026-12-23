"""Routes under /api/v1/filters: the validate endpoint and the access rule."""

import pytest
from fastapi.testclient import TestClient
from utils.mistral import CallerCredentials, install_caller_credentials

from conftest import build_app

VALID_FILTER = 'Show\n\tBaseType == "Chaos Orb"\n\tSetBorderColor 255 220 0 255\n\tSetFontSize 38\n'


def _credentials() -> CallerCredentials:
    return CallerCredentials(server_url="https://gateway.test/v1/proxy", token="tok-caller")


@pytest.fixture
def client() -> TestClient:
    install_caller_credentials(_credentials)
    return TestClient(build_app(serves=("/api/v1/filters",)))


def test_validate_accepts_a_valid_filter(client: TestClient) -> None:
    res = client.post(
        "/api/v1/filters/validate",
        json={"filter_text": VALID_FILTER, "high_value_names": ["Chaos Orb"]},
    )
    assert res.status_code == 200
    issues = res.json()["issues"]
    assert [i for i in issues if i["severity"] == "error"] == []


def test_validate_flags_an_unknown_action(client: TestClient) -> None:
    res = client.post(
        "/api/v1/filters/validate",
        json={"filter_text": 'Show\n\tBaseType == "Chaos Orb"\n\tSetSparkles 1\n'},
    )
    assert res.status_code == 200
    issues = res.json()["issues"]
    assert any(i["severity"] == "error" and "unknown action" in i["message"] for i in issues)


def test_validate_flags_a_hidden_high_value_item(client: TestClient) -> None:
    res = client.post(
        "/api/v1/filters/validate",
        json={
            "filter_text": 'Hide\n\tBaseType == "Exalted Orb"\n',
            "high_value_names": ["Exalted Orb"],
        },
    )
    assert res.status_code == 200
    issues = res.json()["issues"]
    assert any(i["severity"] == "error" and "Exalted Orb" in i["message"] for i in issues)


def test_routes_refuse_an_anonymous_caller() -> None:
    install_caller_credentials(None)
    anonymous = TestClient(build_app(serves=("/api/v1/filters",)))
    res = anonymous.post("/api/v1/filters/validate", json={"filter_text": VALID_FILTER})
    assert res.status_code == 401
