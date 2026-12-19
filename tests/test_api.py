"""API integration tests: public/admin routes, auth, simulate, ingest, resolve, and errors."""

from __future__ import annotations

import asyncio
import json
import re
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.config import (
    DEV_ADMIN_TOKEN,
    DEV_INGEST_TOKEN,
    Settings,
)
from app.db import connect
from app.main import create_app
from app.models import DEMO_MARKETS
from app.zcash_client import FIXTURE_MARKET_ADDRESSES, FIXTURE_PAYOUT_ADDRESSES

PUBLIC_MARKET_KEYS = {
    "id",
    "question",
    "description",
    "closes_at",
    "status",
    "outcome",
    "accepting_bets",
    "shielded_address",
    "yes_pool_zatoshi",
    "no_pool_zatoshi",
    "total_pool_zatoshi",
    "yes_probability_pct",
    "no_probability_pct",
    "yes_multiplier",
    "no_multiplier",
}
PAYOUT_SUMMARY_KEYS = {
    "distribution_mode",
    "fee_bps",
    "payout_job_count",
    "distributed_tx_count",
    "pending_job_count",
    "total_entitled_zatoshi",
    "total_distributed_zatoshi",
    "rounding_dust_zatoshi",
}
ADMIN_PAYOUT_KEYS = {
    "id",
    "payout_addr",
    "amount_zatoshi",
    "status",
    "payout_txid",
    "created_at",
    "settled_at",
}
FIXTURE_SUMMARY = {
    "distribution_mode": "simulated",
    "fee_bps": 0,
    "payout_job_count": 2,
    "distributed_tx_count": 2,
    "pending_job_count": 0,
    "total_entitled_zatoshi": 210_000_000,
    "total_distributed_zatoshi": 210_000_000,
    "rounding_dust_zatoshi": 0,
}


def assert_error(response: Any, status: int, code: str) -> dict[str, Any]:
    assert response.status_code == status, response.text
    body = response.json()
    assert set(body.keys()) == {"error"}
    assert set(body["error"].keys()) == {"code", "message"}
    assert body["error"]["code"] == code
    assert isinstance(body["error"]["message"], str) and body["error"]["message"]
    return body


def _execute_sql(db_path: str, sql: str, params: tuple[Any, ...] = ()) -> None:
    async def _run() -> None:
        conn = await connect(db_path)
        try:
            await conn.execute(sql, params)
        finally:
            await conn.close()

    asyncio.run(_run())


def _market_payload(market_id: str = "api-test-market", **extra: Any) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "id": market_id,
        "question": "Will the API test pass?",
        "description": "Integration test market",
        "closes_at": "2030-01-01T00:00:00Z",
    }
    payload.update(extra)
    return payload


# ---------------------------------------------------------------------------
# Seeded public reads
# ---------------------------------------------------------------------------


def test_seeded_markets_public_list_detail_and_open_summary(make_settings) -> None:
    settings = make_settings(seed_demo_markets=True)
    with TestClient(create_app(settings)) as client:
        list_resp = client.get("/api/markets")
        assert list_resp.status_code == 200
        body = list_resp.json()
        assert set(body.keys()) == {"mode", "simulator_enabled", "server_time", "markets"}
        assert body["mode"] == "simulated"
        assert body["simulator_enabled"] is True
        assert body["server_time"].endswith("Z")
        assert len(body["markets"]) == 3
        assert {m["id"] for m in body["markets"]} == {m["id"] for m in DEMO_MARKETS}
        raw_list = list_resp.text
        for market in body["markets"]:
            assert set(market.keys()) == PUBLIC_MARKET_KEYS
            assert market["status"] == "OPEN"
            assert market["outcome"] is None
            assert market["accepting_bets"] is True
            assert market["yes_pool_zatoshi"] == market["no_pool_zatoshi"] == 0
            assert market["total_pool_zatoshi"] == 0
            assert market["yes_probability_pct"] == 0.0
            assert market["no_probability_pct"] == 0.0
            assert market["yes_multiplier"] is None
            assert market["no_multiplier"] is None
            assert market["shielded_address"].startswith("utest1")
            assert market["shielded_address"] in FIXTURE_MARKET_ADDRESSES.values()
        assert "payout_addr" not in raw_list
        assert "txid" not in raw_list
        assert "recent_bets" not in raw_list

        detail_resp = client.get("/api/markets/zec-above-100-2026")
        assert detail_resp.status_code == 200
        detail = detail_resp.json()
        assert set(detail.keys()) == {"mode", "simulator_enabled", "server_time", "market", "recent_bets"}
        assert set(detail["market"].keys()) == PUBLIC_MARKET_KEYS
        assert detail["recent_bets"] == []
        assert "payout_addr" not in detail_resp.text

        assert_error(client.get("/api/markets/does-not-exist"), 404, "MARKET_NOT_FOUND")

        summary = client.get("/api/markets/zec-above-100-2026/payouts/summary")
        assert summary.status_code == 200
        assert summary.json() == {
            "market_id": "zec-above-100-2026",
            "status": "OPEN",
            "outcome": None,
            "payout_summary": None,
        }
        assert_error(client.get("/api/markets/nope/payouts/summary"), 404, "MARKET_NOT_FOUND")

        # HTML shells exist (placeholder UI for now) and embed no secrets.
        for path in ("/", "/admin"):
            html = client.get(path)
            assert html.status_code == 200
            assert "Z-Predict" in html.text
            assert settings.admin_token not in html.text
            assert settings.ingest_token not in html.text
            assert "Cache-Control" in html.headers

        # Docs routes are disabled: only the intended API surface exists.
        assert_error(client.get("/openapi.json"), 404, "NOT_FOUND")


def test_static_ui_shell_and_local_assets_served(client) -> None:
    for path in ("/", "/admin"):
        response = client.get(path)
        assert response.status_code == 200
        assert response.headers["content-type"].startswith("text/html")
        assert response.headers.get("cache-control") == "no-cache"
        html = response.text
        for required in (
            'id="markets-grid"',
            'id="market-filters"',
            'id="market-detail"',
            'id="place-bet-modal"',
            'id="admin-demo-panel"',
            'id="admin-token"',
            'src="/static/qr.js"',
            'src="/static/app.js"',
        ):
            assert required in html, required
        # Only the Tailwind CDN may be an external asset; QR/app scripts are local.
        external = re.findall(r"https?://[^\s\"'<>]+", html)
        assert external == ["https://cdn.tailwindcss.com"], external
        assert "open" not in re.search(r"<details[^>]*id=\"admin-demo-panel\"[^>]*>", html).group(0)

    app_js = client.get("/static/app.js")
    assert app_js.status_code == 200
    assert "window.ZPredictApp" in app_js.text
    assert "/api/dev/simulate-bet" in app_js.text
    assert "window.ZPredictQR.toSvg" in app_js.text

    qr_js = client.get("/static/qr.js")
    assert qr_js.status_code == 200
    assert "window.ZPredictQR" in qr_js.text
    assert "toSvg" in qr_js.text
    for forbidden in ("http://", "https://", "XMLHttpRequest", "fetch("):
        assert forbidden not in qr_js.text


def test_recent_bets_allowlist_order_and_cap(client, create_market, simulate_bet) -> None:
    market_id = "recent-tape-market"
    assert create_market(market_id).status_code == 201
    amounts = []
    for i in range(1, 13):
        amount = i * 1_000_000
        amounts.append(amount)
        side = "YES" if i % 2 == 1 else "NO"
        response = simulate_bet(market_id, side=side, amount_zatoshi=amount, payout_label="A")
        assert response.status_code == 200, response.text

    detail_resp = client.get(f"/api/markets/{market_id}")
    assert detail_resp.status_code == 200
    detail = detail_resp.json()
    recent = detail["recent_bets"]
    assert len(recent) == 10
    assert all(set(item.keys()) == {"side", "amount_zatoshi", "created_at"} for item in recent)
    assert [item["amount_zatoshi"] for item in recent] == list(reversed(amounts))[:10]
    assert recent[0]["side"] == "NO"  # #12 is NO
    assert all(item["created_at"].endswith("Z") for item in recent)
    assert detail["market"]["yes_pool_zatoshi"] == 36_000_000
    assert detail["market"]["no_pool_zatoshi"] == 42_000_000
    assert detail["market"]["total_pool_zatoshi"] == 78_000_000
    for forbidden in ("payout_addr", "txid", "memo", '"source"', "sim-payout"):
        assert forbidden not in detail_resp.text


# ---------------------------------------------------------------------------
# Admin market creation
# ---------------------------------------------------------------------------


def test_admin_create_market_auth_validation_and_duplicate(client, admin_headers) -> None:
    payload = _market_payload("admin-created-market")

    assert_error(client.post("/api/markets", json=payload), 401, "UNAUTHORIZED")
    assert_error(
        client.post("/api/markets", json=payload, headers={"X-Admin-Token": "wrong"}), 401, "UNAUTHORIZED"
    )

    created_resp = client.post("/api/markets", json=payload, headers=admin_headers)
    assert created_resp.status_code == 201
    created = created_resp.json()
    assert set(created.keys()) == {"market"}
    market = created["market"]
    assert set(market.keys()) == PUBLIC_MARKET_KEYS
    assert market["id"] == "admin-created-market"
    assert market["status"] == "OPEN"
    assert market["outcome"] is None
    assert market["accepting_bets"] is True
    assert market["yes_pool_zatoshi"] == market["no_pool_zatoshi"] == 0
    assert market["shielded_address"].startswith("utest1")

    alias_resp = client.post(
        "/api/markets",
        json=_market_payload("alias-header-market", shielded_address=FIXTURE_MARKET_ADDRESSES["zec-above-100-2026"]),
        headers={"ADMIN_TOKEN": admin_headers["X-Admin-Token"]},
    )
    assert alias_resp.status_code == 201
    assert alias_resp.json()["market"]["shielded_address"] == FIXTURE_MARKET_ADDRESSES["zec-above-100-2026"]

    assert_error(client.post("/api/markets", json=payload, headers=admin_headers), 409, "MARKET_EXISTS")

    listed = client.get("/api/markets").json()["markets"]
    assert "admin-created-market" in {m["id"] for m in listed}

    invalid_payloads = [
        _market_payload("bad-slug!", question="Q?"),
        _market_payload("past-close-market", closes_at="2020-01-01T00:00:00Z"),
        _market_payload("naive-close-market", closes_at="2030-01-01T00:00:00"),
        _market_payload("bad-address-market", shielded_address="t1CANARY-transparent"),
        _market_payload("bad-address-market-2", shielded_address="u1" + "q" * 80),
        _market_payload("extra-field-market", unexpected="CANARY-extra"),
        _market_payload("blank-question-market", question="   "),
    ]
    for bad in invalid_payloads:
        response = client.post("/api/markets", json=bad, headers=admin_headers)
        body = assert_error(response, 422, "INVALID_REQUEST")
        assert "CANARY" not in response.text
        assert "t1CANARY" not in response.text
        assert "u1" + "q" * 20 not in response.text
        assert "message" in body["error"]

    # Invalid fields must not have created markets.
    ids = {m["id"] for m in client.get("/api/markets").json()["markets"]}
    for bad in invalid_payloads:
        assert bad["id"] not in ids


# ---------------------------------------------------------------------------
# Simulator + resolve + payout summary/admin queue
# ---------------------------------------------------------------------------


def test_fixture_simulate_resolve_summary_and_admin_queue(
    client, admin_headers, create_market, seed_fixture_bets
) -> None:
    market_id = "zec-above-100-2026"
    assert create_market(market_id).status_code == 201
    assert create_market("other-open-market").status_code == 201

    responses = seed_fixture_bets(market_id)
    for response in responses:
        assert response.status_code == 200, response.text
        body = response.json()
        assert set(body.keys()) == {"accepted", "market"}
        assert body["accepted"] is True
        assert "payout_addr" not in response.text
        assert "sim-" not in response.text

    detail = client.get(f"/api/markets/{market_id}").json()["market"]
    assert detail["yes_pool_zatoshi"] == 150_000_000
    assert detail["no_pool_zatoshi"] == 60_000_000
    assert detail["total_pool_zatoshi"] == 210_000_000
    assert detail["yes_probability_pct"] == 71.43
    assert detail["no_probability_pct"] == 28.57
    assert detail["yes_multiplier"] == 1.4
    assert detail["no_multiplier"] == 3.5

    # Public summary for OPEN is 200 with null; admin queue for OPEN is 409.
    open_summary = client.get(f"/api/markets/{market_id}/payouts/summary").json()
    assert open_summary["payout_summary"] is None
    assert_error(
        client.get("/api/admin/markets/other-open-market/payouts", headers=admin_headers),
        409,
        "MARKET_NOT_RESOLVED",
    )
    assert_error(client.get(f"/api/admin/markets/{market_id}/payouts"), 401, "UNAUTHORIZED")

    resolve_body = {"outcome": "YES"}
    assert_error(client.post(f"/api/markets/{market_id}/resolve", json=resolve_body), 401, "UNAUTHORIZED")
    assert_error(
        client.post(
            f"/api/markets/{market_id}/resolve",
            json=resolve_body,
            headers={"X-Admin-Token": "wrong"},
        ),
        401,
        "UNAUTHORIZED",
    )
    invalid_outcome = client.post(
        f"/api/markets/{market_id}/resolve",
        json={"outcome": "MAYBE"},
        headers=admin_headers,
    )
    assert invalid_outcome.status_code == 422
    assert invalid_outcome.json()["error"]["code"] in {"INVALID_REQUEST", "INVALID_OUTCOME"}
    assert_error(
        client.post("/api/markets/unknown-market/resolve", json=resolve_body, headers=admin_headers),
        404,
        "MARKET_NOT_FOUND",
    )

    resolved_resp = client.post(
        f"/api/markets/{market_id}/resolve", json=resolve_body, headers=admin_headers
    )
    assert resolved_resp.status_code == 200, resolved_resp.text
    resolved = resolved_resp.json()
    assert set(resolved.keys()) == {"market", "payout_summary"}
    assert resolved["market"]["status"] == "RESOLVED"
    assert resolved["market"]["outcome"] == "YES"
    assert resolved["market"]["accepting_bets"] is False
    assert resolved["payout_summary"] == FIXTURE_SUMMARY
    assert set(resolved["payout_summary"].keys()) == PAYOUT_SUMMARY_KEYS
    for payout_addr in FIXTURE_PAYOUT_ADDRESSES.values():
        assert payout_addr not in resolved_resp.text
    assert "sim-payout" not in resolved_resp.text

    replay = client.post(f"/api/markets/{market_id}/resolve", json=resolve_body, headers=admin_headers)
    assert_error(replay, 409, "MARKET_ALREADY_RESOLVED")

    public_summary_resp = client.get(f"/api/markets/{market_id}/payouts/summary")
    assert public_summary_resp.status_code == 200
    public_summary = public_summary_resp.json()
    assert set(public_summary.keys()) == {"market_id", "status", "outcome", "payout_summary"}
    assert public_summary["market_id"] == market_id
    assert public_summary["status"] == "RESOLVED"
    assert public_summary["outcome"] == "YES"
    assert public_summary["payout_summary"] == FIXTURE_SUMMARY
    for payout_addr in FIXTURE_PAYOUT_ADDRESSES.values():
        assert payout_addr not in public_summary_resp.text
    assert "sim-payout" not in public_summary_resp.text

    # Reproducing the resolve response twice must not duplicate payout jobs.
    assert_error(
        client.get("/api/admin/markets/unknown-market/payouts", headers=admin_headers),
        404,
        "MARKET_NOT_FOUND",
    )
    assert_error(
        client.get(f"/api/admin/markets/{market_id}/payouts", headers={"X-Admin-Token": "wrong"}),
        401,
        "UNAUTHORIZED",
    )
    queue_resp = client.get(f"/api/admin/markets/{market_id}/payouts", headers=admin_headers)
    assert queue_resp.status_code == 200
    queue = queue_resp.json()
    assert set(queue.keys()) == {
        "market_id",
        "status",
        "outcome",
        "distribution_mode",
        "backend_status",
        "payout_summary",
        "payouts",
    }
    assert queue["status"] == "RESOLVED"
    assert queue["outcome"] == "YES"
    assert queue["distribution_mode"] == "simulated"
    assert queue["backend_status"] == "ok"
    assert queue["payout_summary"] == FIXTURE_SUMMARY
    payouts = queue["payouts"]
    assert len(payouts) == 2
    for payout in payouts:
        assert set(payout.keys()) == ADMIN_PAYOUT_KEYS
        assert payout["amount_zatoshi"] == 105_000_000
        assert payout["status"] == "SIMULATED_PAID"
        assert payout["payout_addr"] in {FIXTURE_PAYOUT_ADDRESSES["A"], FIXTURE_PAYOUT_ADDRESSES["B"]}
        assert re.fullmatch(rf"sim-payout-{re.escape(market_id)}-[0-9a-f]{{32}}", payout["payout_txid"])
        assert payout["created_at"].endswith("Z")
        assert payout["settled_at"].endswith("Z")
    assert {p["payout_addr"] for p in payouts} == {
        FIXTURE_PAYOUT_ADDRESSES["A"],
        FIXTURE_PAYOUT_ADDRESSES["B"],
    }

    # Admin list route does not exist; the admin view uses public markets + queue.
    assert_error(client.get("/api/admin/markets", headers=admin_headers), 404, "NOT_FOUND")


def test_rounding_example_through_api(client, admin_headers, create_market, simulate_bet) -> None:
    market_id = "rounding-api-market"
    assert create_market(market_id).status_code == 201
    assert simulate_bet(market_id, side="YES", amount_zatoshi=200_000_000, payout_label="A").status_code == 200
    assert simulate_bet(market_id, side="YES", amount_zatoshi=100_000_000, payout_label="B").status_code == 200
    assert simulate_bet(market_id, side="NO", amount_zatoshi=100_000_000, payout_label="C").status_code == 200

    resolved = client.post(
        f"/api/markets/{market_id}/resolve", json={"outcome": "YES"}, headers=admin_headers
    )
    assert resolved.status_code == 200, resolved.text
    summary = resolved.json()["payout_summary"]
    assert summary == {
        "distribution_mode": "simulated",
        "fee_bps": 0,
        "payout_job_count": 2,
        "distributed_tx_count": 2,
        "pending_job_count": 0,
        "total_entitled_zatoshi": 399_999_999,
        "total_distributed_zatoshi": 399_999_999,
        "rounding_dust_zatoshi": 1,
    }
    queue = client.get(f"/api/admin/markets/{market_id}/payouts", headers=admin_headers).json()
    amounts = {p["payout_addr"]: p["amount_zatoshi"] for p in queue["payouts"]}
    assert amounts == {
        FIXTURE_PAYOUT_ADDRESSES["A"]: 266_666_666,
        FIXTURE_PAYOUT_ADDRESSES["B"]: 133_333_333,
    }


def test_void_and_empty_market_resolution_through_api(
    client, admin_headers, create_market, simulate_bet
) -> None:
    empty_id = "empty-void-market"
    assert create_market(empty_id).status_code == 201
    empty_resolve = client.post(
        f"/api/markets/{empty_id}/resolve", json={"outcome": "YES"}, headers=admin_headers
    )
    assert empty_resolve.status_code == 200
    assert empty_resolve.json()["market"]["status"] == "VOID"
    assert empty_resolve.json()["market"]["outcome"] is None
    assert empty_resolve.json()["payout_summary"] == {
        "distribution_mode": "simulated",
        "fee_bps": 0,
        "payout_job_count": 0,
        "distributed_tx_count": 0,
        "pending_job_count": 0,
        "total_entitled_zatoshi": 0,
        "total_distributed_zatoshi": 0,
        "rounding_dust_zatoshi": 0,
    }
    empty_queue = client.get(f"/api/admin/markets/{empty_id}/payouts", headers=admin_headers).json()
    assert empty_queue["payouts"] == []

    one_sided_id = "one-sided-void-market"
    assert create_market(one_sided_id).status_code == 201
    assert simulate_bet(one_sided_id, side="NO", amount_zatoshi=40_000_000, payout_label="C").status_code == 200
    assert simulate_bet(one_sided_id, side="NO", amount_zatoshi=60_000_000, payout_label="D").status_code == 200
    void_resp = client.post(
        f"/api/markets/{one_sided_id}/resolve", json={"outcome": "YES"}, headers=admin_headers
    )
    assert void_resp.status_code == 200, void_resp.text
    void_body = void_resp.json()
    assert void_body["market"]["status"] == "VOID"
    assert void_body["market"]["outcome"] is None
    assert void_body["market"]["accepting_bets"] is False
    assert void_body["payout_summary"] == {
        "distribution_mode": "simulated",
        "fee_bps": 0,
        "payout_job_count": 2,
        "distributed_tx_count": 2,
        "pending_job_count": 0,
        "total_entitled_zatoshi": 100_000_000,
        "total_distributed_zatoshi": 100_000_000,
        "rounding_dust_zatoshi": 0,
    }
    queue = client.get(f"/api/admin/markets/{one_sided_id}/payouts", headers=admin_headers).json()
    refunds = {p["payout_addr"]: p["amount_zatoshi"] for p in queue["payouts"]}
    assert refunds == {
        FIXTURE_PAYOUT_ADDRESSES["C"]: 40_000_000,
        FIXTURE_PAYOUT_ADDRESSES["D"]: 60_000_000,
    }
    assert {p["status"] for p in queue["payouts"]} == {"SIMULATED_PAID"}

    # NO outcome on the same one-sided pool would be a normal win for C/D; this checks
    # the market is immutable after VOID.
    assert_error(
        client.post(f"/api/markets/{one_sided_id}/resolve", json={"outcome": "NO"}, headers=admin_headers),
        409,
        "MARKET_ALREADY_RESOLVED",
    )


# ---------------------------------------------------------------------------
# Simulator gate, validation, closed market
# ---------------------------------------------------------------------------


def test_simulator_gate_disabled_and_real_mode(make_settings, tmp_path) -> None:
    disabled = make_settings(enable_simulator=False, seed_demo_markets=False)
    with TestClient(create_app(disabled)) as client:
        headers = {"X-Admin-Token": disabled.admin_token}
        created = client.post("/api/markets", json=_market_payload("disabled-sim-market"), headers=headers)
        assert created.status_code == 201
        assert client.get("/api/markets").json()["simulator_enabled"] is False
        resp = client.post(
            "/api/dev/simulate-bet",
            json={
                "market_id": "disabled-sim-market",
                "side": "YES",
                "amount_zatoshi": 1_000_000,
                "payout_addr": FIXTURE_PAYOUT_ADDRESSES["A"],
            },
        )
        assert_error(resp, 404, "SIMULATOR_UNAVAILABLE")

    real = make_settings(
        zec_mode="real",
        admin_token="real-admin-token",
        ingest_token="real-ingest-token",
        seed_demo_markets=False,
        database_path=str(tmp_path / "real-gate.db"),
    )
    with TestClient(create_app(real)) as client:
        headers = {"X-Admin-Token": real.admin_token}
        created = client.post(
            "/api/markets",
            json=_market_payload(
                "real-sim-disabled",
                shielded_address=FIXTURE_MARKET_ADDRESSES["zec-above-100-2026"],
            ),
            headers=headers,
        )
        assert created.status_code == 201, created.text
        listing = client.get("/api/markets").json()
        assert listing["mode"] == "real"
        assert listing["simulator_enabled"] is False
        resp = client.post(
            "/api/dev/simulate-bet",
            json={
                "market_id": "real-sim-disabled",
                "side": "YES",
                "amount_zatoshi": 1_000_000,
                "payout_addr": FIXTURE_PAYOUT_ADDRESSES["A"],
            },
        )
        assert_error(resp, 404, "SIMULATOR_UNAVAILABLE")


def test_simulate_validation_and_error_redaction(client, create_market) -> None:
    market_id = "sim-validation-market"
    assert create_market(market_id).status_code == 201
    valid = {
        "market_id": market_id,
        "side": "YES",
        "amount_zatoshi": 10_000_000,
        "payout_addr": FIXTURE_PAYOUT_ADDRESSES["A"],
    }

    canary_cases = [
        ("bad-address", {**valid, "payout_addr": "t1CANARY"}),
        ("extra-field", {**valid, "extra": "CANARY"}),
    ]
    for label, payload in canary_cases:
        resp = client.post("/api/dev/simulate-bet", json=payload)
        assert resp.status_code == 422, label
        assert "CANARY" not in resp.text

    bad_side = client.post("/api/dev/simulate-bet", json={**valid, "side": "yes"})
    assert bad_side.status_code == 422
    for bad_amount in (0, -1, 1.5, True, "1"):
        resp = client.post("/api/dev/simulate-bet", json={**valid, "amount_zatoshi": bad_amount})
        assert resp.status_code == 422, bad_amount
    assert_error(
        client.post("/api/dev/simulate-bet", json={**valid, "market_id": "missing-market"}),
        404,
        "MARKET_NOT_FOUND",
    )

    # Pools stay untouched after all rejected attempts.
    market = client.get(f"/api/markets/{market_id}").json()["market"]
    assert market["yes_pool_zatoshi"] == market["no_pool_zatoshi"] == 0


def test_time_closed_market_rejects_deposits_but_admin_can_resolve(
    client, admin_headers, create_market, simulate_bet, settings
) -> None:
    market_id = "closed-market"
    assert create_market(market_id).status_code == 201
    _execute_sql(settings.database_path, "UPDATE markets SET closes_at = ? WHERE id = ?", ("2020-01-01T00:00:00.000Z", market_id))

    detail = client.get(f"/api/markets/{market_id}").json()["market"]
    assert detail["status"] == "OPEN"
    assert detail["accepting_bets"] is False

    rejected = simulate_bet(market_id)
    assert_error(rejected, 409, "MARKET_NOT_ACCEPTING_BETS")
    assert client.get(f"/api/markets/{market_id}").json()["market"]["yes_pool_zatoshi"] == 0

    resolved = client.post(
        f"/api/markets/{market_id}/resolve", json={"outcome": "YES"}, headers=admin_headers
    )
    assert resolved.status_code == 200
    assert resolved.json()["market"]["status"] == "VOID"


# ---------------------------------------------------------------------------
# Ingest endpoint: auth, pending confirmations, idempotency, validation, modes
# ---------------------------------------------------------------------------


def test_ingest_auth_pending_duplicate_and_validation(
    client, admin_headers, ingest_headers, create_market, make_memo, settings
) -> None:
    market_id = "zec-above-100-2026"
    assert create_market(market_id).status_code == 201
    base_body = {
        "txid": "live-tx-1",
        "memo": make_memo(market_id, "YES", "A"),
        "amount_zatoshi": 50_000_000,
        "confirmations": 1,
    }

    assert_error(client.post("/api/zcash/ingest", json=base_body), 401, "UNAUTHORIZED")
    assert_error(
        client.post("/api/zcash/ingest", json=base_body, headers={"X-Ingest-Token": "wrong"}),
        401,
        "UNAUTHORIZED",
    )
    # Admin token is not accepted on ingest.
    assert_error(client.post("/api/zcash/ingest", json=base_body, headers=admin_headers), 401, "UNAUTHORIZED")

    pending = client.post(
        "/api/zcash/ingest", json={**base_body, "confirmations": 0}, headers=ingest_headers
    )
    assert pending.status_code == 202
    assert pending.json() == {"accepted": False, "duplicate": False, "pending": True, "market": None}
    market = client.get(f"/api/markets/{market_id}").json()
    assert market["market"]["yes_pool_zatoshi"] == 0
    assert market["recent_bets"] == []

    accepted_resp = client.post("/api/zcash/ingest", json=base_body, headers=ingest_headers)
    assert accepted_resp.status_code == 200, accepted_resp.text
    accepted = accepted_resp.json()
    assert set(accepted.keys()) == {"accepted", "duplicate", "pending", "market"}
    assert accepted["accepted"] is True
    assert accepted["duplicate"] is False
    assert accepted["pending"] is False
    assert accepted["market"]["yes_pool_zatoshi"] == 50_000_000
    for forbidden in (FIXTURE_PAYOUT_ADDRESSES["A"], "live-tx-1", base_body["memo"]):
        assert forbidden not in accepted_resp.text

    # Replaying the same txid is idempotent, even with a different memo/amount.
    replay_body = {
        "txid": "live-tx-1",
        "memo": make_memo(market_id, "NO", "D"),
        "amount_zatoshi": 999_000_000,
        "confirmations": 1,
    }
    replay = client.post("/api/zcash/ingest", json=replay_body, headers=ingest_headers)
    assert replay.status_code == 200
    assert replay.json()["accepted"] is True
    assert replay.json()["duplicate"] is True
    assert replay.json()["pending"] is False
    detail = client.get(f"/api/markets/{market_id}").json()
    assert detail["market"]["yes_pool_zatoshi"] == 50_000_000
    assert detail["market"]["no_pool_zatoshi"] == 0
    assert len(detail["recent_bets"]) == 1

    # Alias header works and source=simulated is used in simulated mode.
    alias_body = {
        "txid": "live-tx-2",
        "memo": make_memo(market_id, "NO", "C"),
        "amount_zatoshi": 40_000_000,
        "confirmations": 1,
    }
    alias = client.post(
        "/api/zcash/ingest", json=alias_body, headers={"INGEST_TOKEN": settings.ingest_token}
    )
    assert alias.status_code == 200
    assert alias.json()["duplicate"] is False
    assert client.get(f"/api/markets/{market_id}").json()["market"]["no_pool_zatoshi"] == 40_000_000

    # Malformed / invalid memos return safe codes and never echo canaries.
    bad_cases = [
        ({"txid": "bad-1", "memo": '{"bad":"CANARY"}', "amount_zatoshi": 1, "confirmations": 1}, 422, "INVALID_MEMO_SCHEMA"),
        (
            {
                "txid": "bad-2",
                "memo": make_memo(market_id, "yes", "A"),
                "amount_zatoshi": 1,
                "confirmations": 1,
            },
            422,
            "INVALID_SIDE",
        ),
        (
            {
                "txid": "bad-3",
                "memo": make_memo(market_id, "YES", payout_addr="t1CANARY"),
                "amount_zatoshi": 1,
                "confirmations": 1,
            },
            422,
            "INVALID_PAYOUT_ADDRESS",
        ),
        (
            {
                "txid": "bad-4",
                "memo": make_memo("unknown-market", "YES", "A"),
                "amount_zatoshi": 1,
                "confirmations": 1,
            },
            404,
            "MARKET_NOT_FOUND",
        ),
        (
            {
                "txid": "bad-5",
                "memo": make_memo(market_id, "YES", "A"),
                "amount_zatoshi": 1,
                "confirmations": 1,
                "extra": "CANARY",
            },
            422,
            "INVALID_REQUEST",
        ),
    ]
    for body, status, code in bad_cases:
        resp = client.post("/api/zcash/ingest", json=body, headers=ingest_headers)
        assert_error(resp, status, code)
        assert "CANARY" not in resp.text

    # Closed / resolved markets reject new deposits.
    closed_id = "closed-ingest-market"
    assert create_market(closed_id).status_code == 201
    _execute_sql(settings.database_path, "UPDATE markets SET closes_at = ? WHERE id = ?", ("2020-01-01T00:00:00.000Z", closed_id))
    closed = client.post(
        "/api/zcash/ingest",
        json={
            "txid": "closed-tx",
            "memo": make_memo(closed_id, "YES", "A"),
            "amount_zatoshi": 1,
            "confirmations": 1,
        },
        headers=ingest_headers,
    )
    assert_error(closed, 409, "MARKET_NOT_ACCEPTING_BETS")

    # Resolved market rejects deposits too.
    resolved_id = "resolved-ingest-market"
    assert create_market(resolved_id).status_code == 201
    assert client.post(
        f"/api/markets/{resolved_id}/resolve", json={"outcome": "YES"}, headers=admin_headers
    ).status_code == 200
    resolved = client.post(
        "/api/zcash/ingest",
        json={
            "txid": "resolved-tx",
            "memo": make_memo(resolved_id, "YES", "A"),
            "amount_zatoshi": 1,
            "confirmations": 1,
        },
        headers=ingest_headers,
    )
    assert_error(resolved, 409, "MARKET_NOT_ACCEPTING_BETS")


def test_real_mode_ingest_produces_pending_payout_queue(make_settings, make_memo) -> None:
    real = make_settings(
        zec_mode="real",
        admin_token="real-admin-token",
        ingest_token="real-ingest-token",
        seed_demo_markets=False,
    )
    with TestClient(create_app(real)) as client:
        admin = {"X-Admin-Token": real.admin_token}
        ingest = {"X-Ingest-Token": real.ingest_token}
        market_id = "real-mode-market"
        created = client.post(
            "/api/markets",
            json=_market_payload(
                market_id, shielded_address=FIXTURE_MARKET_ADDRESSES["zec-above-100-2026"]
            ),
            headers=admin,
        )
        assert created.status_code == 201, created.text
        listing = client.get("/api/markets").json()
        assert listing["mode"] == "real"
        assert listing["simulator_enabled"] is False

        body = {
            "txid": "real-tx-1",
            "memo": make_memo(market_id, "YES", "A"),
            "amount_zatoshi": 75_000_000,
            "confirmations": 1,
        }
        accepted = client.post("/api/zcash/ingest", json=body, headers=ingest)
        assert accepted.status_code == 200, accepted.text
        assert accepted.json()["accepted"] is True
        assert accepted.json()["market"]["yes_pool_zatoshi"] == 75_000_000

        resolved = client.post(
            f"/api/markets/{market_id}/resolve", json={"outcome": "YES"}, headers=admin
        )
        assert resolved.status_code == 200, resolved.text
        summary = resolved.json()["payout_summary"]
        assert summary == {
            "distribution_mode": "pending_real",
            "fee_bps": 0,
            "payout_job_count": 1,
            "distributed_tx_count": 0,
            "pending_job_count": 1,
            "total_entitled_zatoshi": 75_000_000,
            "total_distributed_zatoshi": 0,
            "rounding_dust_zatoshi": 0,
        }
        public_summary = client.get(f"/api/markets/{market_id}/payouts/summary").json()
        assert public_summary["payout_summary"] == summary

        queue = client.get(f"/api/admin/markets/{market_id}/payouts", headers=admin)
        assert queue.status_code == 200
        queue_body = queue.json()
        assert queue_body["backend_status"] == "not_implemented"
        assert queue_body["distribution_mode"] == "pending_real"
        assert len(queue_body["payouts"]) == 1
        payout = queue_body["payouts"][0]
        assert payout["payout_addr"] == FIXTURE_PAYOUT_ADDRESSES["A"]
        assert payout["amount_zatoshi"] == 75_000_000
        assert payout["status"] == "PENDING"
        assert payout["payout_txid"] is None
        assert payout["settled_at"] is None

        # Simulator stays unavailable in real mode.
        sim = client.post(
            "/api/dev/simulate-bet",
            json={
                "market_id": market_id,
                "side": "YES",
                "amount_zatoshi": 1,
                "payout_addr": FIXTURE_PAYOUT_ADDRESSES["A"],
            },
        )
        assert_error(sim, 404, "SIMULATOR_UNAVAILABLE")


def test_startup_mode_consistency_fails_closed(client, create_market, make_settings) -> None:
    assert create_market("simulated-db-market").status_code == 201
    real = make_settings(
        zec_mode="real",
        admin_token="real-admin-token",
        ingest_token="real-ingest-token",
        seed_demo_markets=False,
    )
    with pytest.raises(RuntimeError, match="Database mode mismatch"):
        with TestClient(create_app(real)):
            pass


# ---------------------------------------------------------------------------
# Settings validation
# ---------------------------------------------------------------------------


def test_settings_validation_and_env_loading(make_settings, monkeypatch) -> None:
    # Real mode refuses default/dev tokens, identical tokens, and mainnet.
    with pytest.raises(ValueError):
        make_settings(zec_mode="real", admin_token=DEV_ADMIN_TOKEN, ingest_token=DEV_INGEST_TOKEN)
    with pytest.raises(ValueError):
        make_settings(zec_mode="real", admin_token="", ingest_token="real-ingest")
    with pytest.raises(ValueError):
        make_settings(zec_mode="real", admin_token=DEV_ADMIN_TOKEN, ingest_token="real-ingest")
    with pytest.raises(ValueError):
        make_settings(zec_mode="real", admin_token="real-admin", ingest_token=DEV_INGEST_TOKEN)
    with pytest.raises(ValueError):
        make_settings(zec_network="mainnet")
    with pytest.raises(ValueError):
        make_settings(admin_token="same", ingest_token="same")
    with pytest.raises(ValueError):
        make_settings(zec_mode="mock")

    valid_real = make_settings(
        zec_mode="real",
        admin_token="real-admin",
        ingest_token="real-ingest",
        enable_simulator=True,
    )
    assert valid_real.enable_simulator_effective is False
    assert valid_real.simulator_enabled is False
    disabled_sim = make_settings(enable_simulator=False)
    assert disabled_sim.simulator_enabled is False
    assert make_settings().simulator_enabled is True

    env = {
        "ZEC_MODE": "simulated",
        "ZEC_NETWORK": "testnet",
        "DATABASE_PATH": "data/custom.db",
        "ADMIN_TOKEN": "env-admin-token",
        "INGEST_TOKEN": "env-ingest-token",
        "ENABLE_SIMULATOR": "false",
        "SEED_DEMO_MARKETS": "false",
        "MIN_CONFIRMATIONS": "2",
        "LIGHTWALLETD_URL": "",
        "RECENT_BETS_LIMIT": "7",
    }
    for key, value in env.items():
        monkeypatch.setenv(key, value)
    loaded = Settings.from_env()
    assert loaded.database_path == "data/custom.db"
    assert loaded.admin_token == "env-admin-token"
    assert loaded.ingest_token == "env-ingest-token"
    assert loaded.enable_simulator is False
    assert loaded.seed_demo_markets is False
    assert loaded.min_confirmations == 2
    assert loaded.recent_bets_limit == 7
    assert loaded.simulator_enabled is False

    monkeypatch.setenv("ZEC_MODE", "invalid")
    with pytest.raises(ValueError):
        Settings.from_env()
    monkeypatch.setenv("ZEC_MODE", "simulated")
    monkeypatch.setenv("MIN_CONFIRMATIONS", "0")
    with pytest.raises(ValueError):
        Settings.from_env()
