"""Focused tests for optional MARKET_SHIELDED_ADDR configuration."""

from __future__ import annotations

from fastapi.testclient import TestClient
import pytest

from app.config import Settings
from app.main import create_app
from app.models import DEMO_MARKETS
from app.zcash_client import (
    FIXTURE_MAINNET_ADDRESS,
    FIXTURE_MARKET_ADDRESSES,
    FIXTURE_PAYOUT_ADDRESSES,
    build_zcash_client,
)

OVERRIDE = FIXTURE_PAYOUT_ADDRESSES["A"]


def test_market_shielded_addr_defaults_to_fixture_address(make_settings) -> None:
    settings = make_settings(seed_demo_markets=True)
    assert settings.market_shielded_addr is None
    with TestClient(create_app(settings)) as client:
        markets = client.get("/api/markets").json()["markets"]
    addresses = {market["id"]: market["shielded_address"] for market in markets}
    assert addresses == {market["id"]: FIXTURE_MARKET_ADDRESSES[market["id"]] for market in DEMO_MARKETS}


def test_market_shielded_addr_override_flows_to_public_markets_and_new_markets(make_settings) -> None:
    settings = make_settings(seed_demo_markets=True, market_shielded_addr=OVERRIDE)
    assert settings.market_shielded_addr == OVERRIDE
    with TestClient(create_app(settings)) as client:
        markets = client.get("/api/markets").json()["markets"]
        assert {market["shielded_address"] for market in markets} == {OVERRIDE}

        detail = client.get("/api/markets/zec-above-100-2026").json()
        assert detail["market"]["shielded_address"] == OVERRIDE

        created = client.post(
            "/api/markets",
            json={
                "id": "env-address-market",
                "question": "Will the env address flow?",
                "closes_at": "2030-01-01T00:00:00Z",
            },
            headers={"X-Admin-Token": settings.admin_token},
        )
        assert created.status_code == 201, created.text
        assert created.json()["market"]["shielded_address"] == OVERRIDE


def test_market_shielded_addr_client_validation_and_override(make_settings) -> None:
    default_client = build_zcash_client("simulated")
    assert default_client.get_market_address("astana-minus20-jan-2027") == FIXTURE_MARKET_ADDRESSES["astana-minus20-jan-2027"]

    override_client = build_zcash_client("simulated", market_shielded_addr=OVERRIDE)
    assert override_client.market_shielded_addr == OVERRIDE
    assert override_client.get_market_address("astana-minus20-jan-2027") == OVERRIDE
    assert override_client.get_market_address("any-new-market") == OVERRIDE

    real_client = build_zcash_client("real", market_shielded_addr=OVERRIDE)
    assert real_client.get_market_address("any-market") == OVERRIDE

    for invalid in (FIXTURE_MAINNET_ADDRESS, "t1CANARY", "utest1invalid", ""):
        with pytest.raises(ValueError, match="MARKET_SHIELDED_ADDR"):
            build_zcash_client("simulated", market_shielded_addr=invalid)
    with pytest.raises(ValueError, match="MARKET_SHIELDED_ADDR"):
        make_settings(market_shielded_addr="   ")
    with pytest.raises(ValueError, match="MARKET_SHIELDED_ADDR"):
        create_app(make_settings(market_shielded_addr=FIXTURE_MAINNET_ADDRESS))


def test_market_shielded_addr_env_loading(monkeypatch) -> None:
    monkeypatch.delenv("MARKET_SHIELDED_ADDR", raising=False)
    assert Settings.from_env().market_shielded_addr is None

    monkeypatch.setenv("MARKET_SHIELDED_ADDR", f"  {OVERRIDE}  ")
    assert Settings.from_env().market_shielded_addr == OVERRIDE

    monkeypatch.setenv("MARKET_SHIELDED_ADDR", "   ")
    assert Settings.from_env().market_shielded_addr is None
