"""Shared pytest fixtures for Batch 1 and Batch 2 tests."""

from __future__ import annotations

import itertools
import json
import sys
from pathlib import Path
from typing import Any, Callable

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.config import Settings  # noqa: E402
from app.main import create_app  # noqa: E402
from app.models import DEMO_FIXTURE_BETS  # noqa: E402
from app.zcash_client import FIXTURE_PAYOUT_ADDRESSES  # noqa: E402

DEFAULT_ADMIN_TOKEN = "test-admin-token"
DEFAULT_INGEST_TOKEN = "test-ingest-token"


@pytest.fixture
def make_settings(tmp_path: Path) -> Callable[..., Settings]:
    def _make(**overrides: Any) -> Settings:
        values: dict[str, Any] = {
            "zec_mode": "simulated",
            "zec_network": "testnet",
            "database_path": str(tmp_path / "test.db"),
            "admin_token": DEFAULT_ADMIN_TOKEN,
            "ingest_token": DEFAULT_INGEST_TOKEN,
            "enable_simulator": True,
            "seed_demo_markets": False,
            "min_confirmations": 1,
            "lightwalletd_url": "",
            "recent_bets_limit": 10,
        }
        values.update(overrides)
        return Settings(**values)

    return _make


@pytest.fixture
def settings(make_settings: Callable[..., Settings]) -> Settings:
    return make_settings()


@pytest.fixture
def app(settings: Settings):
    return create_app(settings)


@pytest.fixture
def client(app):
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def admin_headers(settings: Settings) -> dict[str, str]:
    return {"X-Admin-Token": settings.admin_token}


@pytest.fixture
def ingest_headers(settings: Settings) -> dict[str, str]:
    return {"X-Ingest-Token": settings.ingest_token}


@pytest.fixture
def create_market(
    client: TestClient, admin_headers: dict[str, str]
) -> Callable[..., Any]:
    counter = itertools.count(1)

    def _create(
        market_id: str | None = None,
        *,
        question: str = "Will the test event happen?",
        closes_at: str = "2030-01-01T00:00:00Z",
        headers: dict[str, str] | None = None,
        **extra: Any,
    ) -> Any:
        payload: dict[str, Any] = {
            "id": market_id or f"test-market-{next(counter)}",
            "question": question,
            "description": "Test market",
            "closes_at": closes_at,
        }
        payload.update(extra)
        return client.post(
            "/api/markets",
            json=payload,
            headers=admin_headers if headers is None else headers,
        )

    return _create


@pytest.fixture
def simulate_bet(client: TestClient) -> Callable[..., Any]:
    def _simulate(
        market_id: str,
        *,
        side: str = "YES",
        amount_zatoshi: int = 50_000_000,
        payout_addr: str | None = None,
        payout_label: str = "A",
        **extra: Any,
    ) -> Any:
        payload: dict[str, Any] = {
            "market_id": market_id,
            "side": side,
            "amount_zatoshi": amount_zatoshi,
            "payout_addr": payout_addr or FIXTURE_PAYOUT_ADDRESSES[payout_label],
        }
        payload.update(extra)
        return client.post("/api/dev/simulate-bet", json=payload)

    return _simulate


@pytest.fixture
def seed_fixture_bets(simulate_bet: Callable[..., Any]) -> Callable[[str], list[Any]]:
    def _seed(market_id: str = "zec-above-100-2026") -> list[Any]:
        responses = []
        for fixture in DEMO_FIXTURE_BETS:
            responses.append(
                simulate_bet(
                    market_id,
                    side=str(fixture["side"]),
                    amount_zatoshi=int(fixture["amount_zats"]),
                    payout_label=str(fixture["payout_label"]),
                )
            )
        return responses

    return _seed


@pytest.fixture
def make_memo() -> Callable[..., str]:
    def _memo(
        market_id: str = "zec-above-100-2026",
        side: str = "YES",
        payout_label: str = "A",
        payout_addr: str | None = None,
    ) -> str:
        return json.dumps(
            {
                "market_id": market_id,
                "side": side,
                "payout_addr": payout_addr or FIXTURE_PAYOUT_ADDRESSES[payout_label],
            },
            separators=(",", ":"),
        )

    return _memo
