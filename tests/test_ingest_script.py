"""Unit tests for the optional scripts/ingest_testnet_tx.py helper (no network)."""

from __future__ import annotations

import importlib.util
from pathlib import Path
from typing import Any

import pytest

SCRIPT_PATH = Path(__file__).resolve().parents[1] / "scripts" / "ingest_testnet_tx.py"


def _load_ingest_script() -> Any:
    spec = importlib.util.spec_from_file_location("ingest_testnet_tx", SCRIPT_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def ingest_script() -> Any:
    return _load_ingest_script()


def _args(**overrides: str) -> list[str]:
    values = {
        "--base-url": "http://127.0.0.1:8012",
        "--txid": "real-testnet-tx-1",
        "--market-id": "zec-above-100-2026",
        "--side": "YES",
        "--amount-zatoshi": "50000000",
        "--payout-addr": "utest1examplepayout",
        "--confirmations": "2",
    }
    values.update(overrides)
    out: list[str] = []
    for key, value in values.items():
        out.extend([key, value])
    return out


def test_ingest_script_validates_inputs_and_requires_token_before_network(
    ingest_script, monkeypatch, capsys
) -> None:
    def fail_network(*args: Any, **kwargs: Any) -> tuple[int, dict[str, Any]]:
        raise AssertionError("validation/token failure must not send a request")

    monkeypatch.setattr(ingest_script, "_request_json", fail_network)
    monkeypatch.delenv("INGEST_TOKEN", raising=False)

    bad_cases = [
        (_args(**{"--side": "yes"}) + ["--ingest-token", "unit-token"], "side must be YES or NO"),
        (_args(**{"--side": "MAYBE"}) + ["--ingest-token", "unit-token"], "side must be YES or NO"),
        (_args(**{"--amount-zatoshi": "0"}) + ["--ingest-token", "unit-token"], "amount_zatoshi must be an integer greater than 0"),
        (_args(**{"--amount-zatoshi": "-5"}) + ["--ingest-token", "unit-token"], "amount_zatoshi must be an integer greater than 0"),
        (_args(**{"--payout-addr": "   "}) + ["--ingest-token", "unit-token"], "payout_addr must not be empty"),
        (_args(**{"--confirmations": "-1"}) + ["--ingest-token", "unit-token"], "confirmations must be an integer >= 0"),
        (_args(), "INGEST_TOKEN is required"),
    ]
    for argv, expected in bad_cases:
        code = ingest_script.main(argv)
        captured = capsys.readouterr()
        assert code == 2, (argv, code, captured.err)
        assert expected in captured.err, (argv, captured.err)
        assert captured.out == ""
        assert "unit-token" not in captured.err and "unit-token" not in captured.out


def test_ingest_script_posts_canonical_payload_with_env_token(ingest_script, monkeypatch, capsys) -> None:
    secret = "env-ingest-secret-value"
    monkeypatch.setenv("INGEST_TOKEN", secret)
    calls: list[dict[str, Any]] = []

    def fake_request(method: str, url: str, *, headers: dict[str, str] | None = None, payload: dict[str, Any] | None = None, timeout: float = 15.0) -> tuple[int, dict[str, Any]]:
        calls.append({"method": method, "url": url, "headers": headers, "payload": payload, "timeout": timeout})
        return 200, {
            "accepted": True,
            "duplicate": False,
            "pending": False,
            "market": {"id": "zec-above-100-2026", "yes_pool_zatoshi": 50_000_000},
        }

    monkeypatch.setattr(ingest_script, "_request_json", fake_request)
    code = ingest_script.main(_args())
    captured = capsys.readouterr()

    assert code == 0
    assert "ACCEPTED (HTTP 200)" in captured.out
    assert "real-testnet-tx-1" in captured.out
    assert captured.err == ""
    assert secret not in captured.out and secret not in captured.err
    assert calls == [
        {
            "method": "POST",
            "url": "http://127.0.0.1:8012/api/zcash/ingest",
            "headers": {"X-Ingest-Token": secret},
            "payload": {
                "txid": "real-testnet-tx-1",
                "memo": '{"market_id":"zec-above-100-2026","side":"YES","payout_addr":"utest1examplepayout"}',
                "amount_zatoshi": 50_000_000,
                "confirmations": 2,
            },
            "timeout": 15.0,
        }
    ]


def test_ingest_script_status_outputs_and_flag_token(ingest_script, monkeypatch, capsys) -> None:
    secret = "flag-ingest-secret-value"
    monkeypatch.delenv("INGEST_TOKEN", raising=False)
    cases = [
        (
            200,
            {"accepted": True, "duplicate": False, "pending": False, "market": {}},
            "ACCEPTED (HTTP 200)",
            "",
            0,
        ),
        (
            201,
            {"accepted": True, "duplicate": False, "pending": False, "market": {}},
            "ACCEPTED (HTTP 201)",
            "",
            0,
        ),
        (
            200,
            {"accepted": True, "duplicate": True, "pending": False, "market": {}},
            "DUPLICATE txid real-testnet-tx-1 (HTTP 200)",
            "",
            0,
        ),
        (
            202,
            {"accepted": False, "duplicate": False, "pending": True, "market": None},
            "PENDING confirmations (HTTP 202)",
            "",
            0,
        ),
        (
            409,
            {"error": {"code": "DUPLICATE_TXID", "message": "duplicate txid"}},
            "DUPLICATE txid real-testnet-tx-1 (HTTP 409)",
            "",
            0,
        ),
        (
            409,
            {"error": {"code": "MARKET_NOT_ACCEPTING_BETS", "message": "Market is not accepting bets"}},
            "",
            "ERROR (HTTP 409 MARKET_NOT_ACCEPTING_BETS)",
            1,
        ),
        (
            401,
            {"error": {"code": "UNAUTHORIZED", "message": "Invalid or missing ingest token"}},
            "",
            "ERROR (HTTP 401): UNAUTHORIZED",
            1,
        ),
    ]
    for status, body, out_expected, err_expected, expected_code in cases:
        seen: list[dict[str, Any]] = []

        def fake_request(method: str, url: str, *, headers: dict[str, str] | None = None, payload: dict[str, Any] | None = None, timeout: float = 15.0, _status: int = status, _body: dict[str, Any] = body, _seen: list[dict[str, Any]] = seen) -> tuple[int, dict[str, Any]]:
            _seen.append({"headers": headers, "payload": payload})
            return _status, _body

        monkeypatch.setattr(ingest_script, "_request_json", fake_request)
        code = ingest_script.main(_args(**{"--confirmations": "1"}) + ["--ingest-token", secret])
        captured = capsys.readouterr()
        assert code == expected_code, (status, body, captured.out, captured.err)
        assert seen and seen[0]["headers"] == {"X-Ingest-Token": secret}
        assert seen[0]["payload"]["confirmations"] == 1
        assert secret not in captured.out and secret not in captured.err
        if out_expected:
            assert out_expected in captured.out, (status, captured.out)
            assert captured.err == "", (status, captured.err)
        if err_expected:
            assert err_expected in captured.err, (status, captured.err)
            assert captured.out == "", (status, captured.out)
