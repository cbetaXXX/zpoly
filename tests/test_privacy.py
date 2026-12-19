"""Public-surface privacy, allowlist, and log-redaction tests."""

from __future__ import annotations

import logging

from app.zcash_client import FIXTURE_PAYOUT_ADDRESSES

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


def test_public_surfaces_never_expose_sensitive_canaries(
    client, admin_headers, ingest_headers, create_market, seed_fixture_bets, make_memo, settings
) -> None:
    market_id = "privacy-canary-market"
    assert create_market(market_id).status_code == 201
    simulate_responses = seed_fixture_bets(market_id)
    assert all(resp.status_code == 200 for resp in simulate_responses)

    # Add a token-gated ingest deposit with a deliberately unique canary txid and memo.
    canary_txid = "canary-txid-9f3a7c"
    canary_memo = make_memo(market_id, "NO", "D")
    ingest_resp = client.post(
        "/api/zcash/ingest",
        json={
            "txid": canary_txid,
            "memo": canary_memo,
            "amount_zatoshi": 10_000_000,
            "confirmations": 1,
        },
        headers=ingest_headers,
    )
    assert ingest_resp.status_code == 200, ingest_resp.text

    canaries = [
        *FIXTURE_PAYOUT_ADDRESSES.values(),
        canary_txid,
        canary_memo,
        settings.admin_token,
        settings.ingest_token,
    ]

    list_resp = client.get("/api/markets")
    assert list_resp.status_code == 200
    markets = list_resp.json()["markets"]
    assert len(markets) == 1
    assert markets[0]["id"] == market_id
    for canary in canaries:
        assert canary not in list_resp.text
    for forbidden_key in ("payout_addr", "txid", "memo", "source", "recent_bets"):
        assert forbidden_key not in list_resp.text

    detail_resp = client.get(f"/api/markets/{market_id}")
    assert detail_resp.status_code == 200
    detail = detail_resp.json()
    assert set(detail.keys()) == {"mode", "simulator_enabled", "server_time", "market", "recent_bets"}
    assert len(detail["recent_bets"]) == 6
    for entry in detail["recent_bets"]:
        assert set(entry.keys()) == {"side", "amount_zatoshi", "created_at"}
    for canary in canaries:
        assert canary not in detail_resp.text
    for forbidden_key in ("payout_addr", "txid", "memo", "source", "sim-payout"):
        assert forbidden_key not in detail_resp.text

    open_summary_resp = client.get(f"/api/markets/{market_id}/payouts/summary")
    assert open_summary_resp.status_code == 200
    assert open_summary_resp.json() == {
        "market_id": market_id,
        "status": "OPEN",
        "outcome": None,
        "payout_summary": None,
    }
    for canary in canaries:
        assert canary not in open_summary_resp.text

    # Rejected public inputs never echo canaries in 422 bodies.
    bad_simulate = client.post(
        "/api/dev/simulate-bet",
        json={
            "market_id": market_id,
            "side": "YES",
            "amount_zatoshi": 1,
            "payout_addr": "t1CANARY-payout-address",
        },
    )
    assert bad_simulate.status_code == 422
    assert "CANARY" not in bad_simulate.text
    bad_ingest = client.post(
        "/api/zcash/ingest",
        json={
            "txid": "badCANARYtxid",
            "memo": '{"market_id":"CANARY","side":"YES"}',
            "amount_zatoshi": 1,
            "confirmations": 1,
        },
        headers=ingest_headers,
    )
    assert bad_ingest.status_code == 422
    assert "CANARY" not in bad_ingest.text

    # Resolve and check the resolve response and public summary are aggregate-only.
    resolved_resp = client.post(
        f"/api/markets/{market_id}/resolve", json={"outcome": "YES"}, headers=admin_headers
    )
    assert resolved_resp.status_code == 200, resolved_resp.text
    resolved = resolved_resp.json()
    assert set(resolved.keys()) == {"market", "payout_summary"}
    assert set(resolved["payout_summary"].keys()) == PAYOUT_SUMMARY_KEYS
    for canary in canaries:
        assert canary not in resolved_resp.text
    assert "sim-payout" not in resolved_resp.text

    summary_resp = client.get(f"/api/markets/{market_id}/payouts/summary")
    assert summary_resp.status_code == 200
    summary_body = summary_resp.json()
    assert set(summary_body.keys()) == {"market_id", "status", "outcome", "payout_summary"}
    assert set(summary_body["payout_summary"].keys()) == PAYOUT_SUMMARY_KEYS
    for canary in canaries:
        assert canary not in summary_resp.text
    assert "sim-payout" not in summary_resp.text

    # Admin queue is the only response that may include payout addresses/txids, and only
    # after a valid admin token.
    unauth_queue = client.get(f"/api/admin/markets/{market_id}/payouts")
    assert unauth_queue.status_code == 401
    assert unauth_queue.json()["error"]["code"] == "UNAUTHORIZED"
    for canary in canaries:
        assert canary not in unauth_queue.text

    queue_resp = client.get(f"/api/admin/markets/{market_id}/payouts", headers=admin_headers)
    assert queue_resp.status_code == 200
    queue = queue_resp.json()
    assert len(queue["payouts"]) == 2  # winning addresses A and B; C and D lost
    payout_addresses = {p["payout_addr"] for p in queue["payouts"]}
    assert payout_addresses == {
        FIXTURE_PAYOUT_ADDRESSES["A"],
        FIXTURE_PAYOUT_ADDRESSES["B"],
    }
    assert all(p["payout_txid"].startswith(f"sim-payout-{market_id}-") for p in queue["payouts"])
    assert canary_txid not in queue_resp.text  # bet txids are never in the queue response

    # Placeholder HTML shells contain no tokens or data.
    for path in ("/", "/admin"):
        html = client.get(path)
        assert html.status_code == 200
        assert settings.admin_token not in html.text
        assert settings.ingest_token not in html.text
        for address in FIXTURE_PAYOUT_ADDRESSES.values():
            assert address not in html.text


def test_static_assets_contain_no_tokens_or_fixture_addresses(client, settings) -> None:
    sensitive = [settings.admin_token, settings.ingest_token, *FIXTURE_PAYOUT_ADDRESSES.values()]
    for path in ("/", "/admin", "/static/app.js", "/static/qr.js"):
        response = client.get(path)
        assert response.status_code == 200, path
        for canary in sensitive:
            assert canary not in response.text, f"{path} leaked {canary}"
    # The static shell must not embed market data or admin fixtures.
    html = client.get("/").text
    assert "astana-minus20-jan-2027" not in html
    assert "zec-above-100-2026" not in html
    assert "kz-rate-cut-q1-2027" not in html


def test_logs_never_contain_tokens_memos_payout_addresses_or_txids(
    client, admin_headers, ingest_headers, create_market, make_memo, settings, caplog
) -> None:
    market_id = "privacy-log-market"
    assert create_market(market_id).status_code == 201
    caplog.set_level(logging.INFO, logger="zpredict")

    # Exercise success, validation errors, and auth failures while logging.
    valid_ingest = client.post(
        "/api/zcash/ingest",
        json={
            "txid": "log-valid-txid",
            "memo": make_memo(market_id, "YES", "A"),
            "amount_zatoshi": 5_000_000,
            "confirmations": 1,
        },
        headers=ingest_headers,
    )
    assert valid_ingest.status_code == 200
    bad_simulate = client.post(
        "/api/dev/simulate-bet",
        json={
            "market_id": market_id,
            "side": "YES",
            "amount_zatoshi": 1,
            "payout_addr": "t1LOG-CANARY-payout",
        },
    )
    assert bad_simulate.status_code == 422
    bad_ingest = client.post(
        "/api/zcash/ingest",
        json={
            "txid": "log-bad-txid-CANARY",
            "memo": '{"market_id":"log-bad-market-CANARY","side":"YES"}',
            "amount_zatoshi": 1,
            "confirmations": 1,
        },
        headers=ingest_headers,
    )
    assert bad_ingest.status_code == 422
    unauth = client.get(f"/api/admin/markets/{market_id}/payouts")
    assert unauth.status_code == 401
    client.get(f"/api/markets/{market_id}")
    client.get("/api/markets")

    logs = caplog.text
    assert "GET /api/markets" in logs
    for sensitive in (
        settings.admin_token,
        settings.ingest_token,
        "log-valid-txid",
        "log-bad-txid-CANARY",
        "log-bad-market-CANARY",
        "LOG-CANARY-payout",
        FIXTURE_PAYOUT_ADDRESSES["A"],
        make_memo(market_id, "YES", "A"),
    ):
        assert sensitive not in logs, sensitive
