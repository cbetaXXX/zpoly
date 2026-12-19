"""Memo schema, shielded-address validation, and ZcashClient adapter tests."""

from __future__ import annotations

import asyncio
import json
import re

import pytest
from pydantic import ValidationError

from app.models import MEMO_MAX_BYTES, MemoPayload
from app.zcash_client import (
    FIXTURE_MAINNET_ADDRESS,
    FIXTURE_MARKET_ADDRESSES,
    FIXTURE_PAYOUT_ADDRESSES,
    MemoError,
    MockZcashClient,
    RealZcashClient,
    ZcashBackendUnavailable,
    build_zcash_client,
)

VALID_ADDRESS = FIXTURE_PAYOUT_ADDRESSES["A"]
VALID_MEMO = (
    '{"market_id":"zec-above-100-2026","side":"YES","payout_addr":"'
    + VALID_ADDRESS
    + '"}'
)


def _memo(market_id: str = "zec-above-100-2026", side: object = "YES", payout_addr: object = VALID_ADDRESS) -> str:
    return json.dumps({"market_id": market_id, "side": side, "payout_addr": payout_addr}, separators=(",", ":"))


# ---------------------------------------------------------------------------
# MemoPayload strict Pydantic validation
# ---------------------------------------------------------------------------


def test_memo_payload_is_strict_and_forbids_extra_fields() -> None:
    payload = MemoPayload.model_validate({"market_id": "m", "side": "YES", "payout_addr": "utest1x"})
    assert payload.market_id == "m"
    assert payload.side == "YES"
    assert payload.payout_addr == "utest1x"

    with pytest.raises(ValidationError):
        MemoPayload.model_validate({"market_id": "m", "side": "yes", "payout_addr": "utest1x"})
    with pytest.raises(ValidationError):
        MemoPayload.model_validate({"market_id": 1, "side": "YES", "payout_addr": "utest1x"})
    with pytest.raises(ValidationError):
        MemoPayload.model_validate(
            {"market_id": "m", "side": "YES", "payout_addr": "utest1x", "extra": "nope"}
        )
    with pytest.raises(ValidationError):
        MemoPayload.model_validate({"market_id": "   ", "side": "YES", "payout_addr": "utest1x"})
    with pytest.raises(ValidationError):
        MemoPayload.model_validate({"market_id": "m", "side": "YES", "payout_addr": "   "})


# ---------------------------------------------------------------------------
# Memo parser / builder
# ---------------------------------------------------------------------------


def test_valid_spec_example_parses_and_is_within_limit() -> None:
    client = MockZcashClient()
    assert len(VALID_MEMO.encode("utf-8")) == 209
    assert len(VALID_MEMO.encode("utf-8")) <= MEMO_MAX_BYTES

    parsed = client.parse_memo(VALID_MEMO)
    assert parsed == MemoPayload(
        market_id="zec-above-100-2026", side="YES", payout_addr=VALID_ADDRESS
    )
    # bytes input is accepted too
    assert client.parse_memo(VALID_MEMO.encode("utf-8")) == parsed


def test_build_memo_round_trips_canonical_compact_json() -> None:
    client = MockZcashClient()
    built = client.build_memo("zec-above-100-2026", "NO", FIXTURE_PAYOUT_ADDRESSES["D"])
    assert built == (
        '{"market_id":"zec-above-100-2026","side":"NO","payout_addr":"'
        + FIXTURE_PAYOUT_ADDRESSES["D"]
        + '"}'
    )
    assert " " not in built
    assert list(json.loads(built).keys()) == ["market_id", "side", "payout_addr"]
    assert client.parse_memo(built).side == "NO"

    with pytest.raises(MemoError) as exc_info:
        client.build_memo("m", "yes", VALID_ADDRESS)
    assert exc_info.value.code == "INVALID_SIDE"
    assert VALID_ADDRESS not in str(exc_info.value)


INVALID_MEMOS = [
    ("empty", "", "INVALID_MEMO_SCHEMA", ""),
    ("not-json", "not-json-CANARY", "INVALID_MEMO_SCHEMA", "CANARY"),
    (
        "trailing-garbage",
        VALID_MEMO + " trailing-CANARY",
        "INVALID_MEMO_SCHEMA",
        "CANARY",
    ),
    ("array", "[1,2,3]", "INVALID_MEMO_SCHEMA", ""),
    ("missing-key", '{"market_id":"m","side":"YES"}', "INVALID_MEMO_SCHEMA", ""),
    (
        "extra-key",
        '{"market_id":"m","side":"YES","payout_addr":"' + VALID_ADDRESS + '","extra":"CANARY"}',
        "INVALID_MEMO_SCHEMA",
        "CANARY",
    ),
    (
        "duplicate-key",
        '{"market_id":"dupCANARY","side":"YES","side":"NO","payout_addr":"' + VALID_ADDRESS + '"}',
        "INVALID_MEMO_SCHEMA",
        "dupCANARY",
    ),
    (
        "non-string-market",
        '{"market_id":123,"side":"YES","payout_addr":"' + VALID_ADDRESS + '"}',
        "INVALID_MEMO_SCHEMA",
        "",
    ),
    ("empty-market-id", _memo(market_id=""), "INVALID_MEMO_SCHEMA", ""),
    ("whitespace-market-id", _memo(market_id="   "), "INVALID_MEMO_SCHEMA", ""),
    ("oversized-market-id", _memo(market_id="x" * 500), "INVALID_MEMO_SCHEMA", ""),
    ("lowercase-side", _memo(side="yes"), "INVALID_SIDE", ""),
    ("bad-side", _memo(side="MAYBE"), "INVALID_SIDE", ""),
    ("non-string-side", _memo(side=1), "INVALID_MEMO_SCHEMA", ""),
    ("empty-payout", _memo(payout_addr=""), "INVALID_PAYOUT_ADDRESS", ""),
    ("whitespace-payout", _memo(payout_addr="   "), "INVALID_PAYOUT_ADDRESS", ""),
    ("transparent-payout", _memo(payout_addr="t1CANARYtransparent"), "INVALID_PAYOUT_ADDRESS", "CANARY"),
    (
        "sapling-payout",
        _memo(payout_addr="ztestsapling1CANARYsapling"),
        "INVALID_PAYOUT_ADDRESS",
        "CANARY",
    ),
    ("mainnet-payout", _memo(payout_addr=FIXTURE_MAINNET_ADDRESS), "INVALID_PAYOUT_ADDRESS", ""),
    ("bad-checksum", _memo(payout_addr=VALID_ADDRESS[:-1] + "q"), "INVALID_PAYOUT_ADDRESS", ""),
    ("leading-space", _memo(payout_addr=" " + VALID_ADDRESS), "INVALID_PAYOUT_ADDRESS", ""),
    ("uppercase", _memo(payout_addr=VALID_ADDRESS.upper()), "INVALID_PAYOUT_ADDRESS", ""),
]


@pytest.mark.parametrize(("label", "memo", "expected_code", "canary"), INVALID_MEMOS, ids=[row[0] for row in INVALID_MEMOS])
def test_invalid_memos_raise_safe_codes_without_echoing_input(
    label: str, memo: str, expected_code: str, canary: str
) -> None:
    client = MockZcashClient()
    if canary:
        assert canary in memo
    with pytest.raises(MemoError) as exc_info:
        client.parse_memo(memo)
    assert exc_info.value.code == expected_code, label
    if canary:
        assert canary not in str(exc_info.value)
    assert VALID_ADDRESS not in str(exc_info.value)


def test_oversized_memo_is_rejected_before_json_parsing() -> None:
    client = MockZcashClient()
    big = _memo(market_id="m" * (MEMO_MAX_BYTES + 10))
    assert len(big.encode("utf-8")) > MEMO_MAX_BYTES
    with pytest.raises(MemoError) as exc_info:
        client.parse_memo(big)
    assert exc_info.value.code == "INVALID_MEMO_SCHEMA"
    assert "m" * 50 not in str(exc_info.value)


def test_non_utf8_bytes_memo_is_rejected_safely() -> None:
    client = MockZcashClient()
    with pytest.raises(MemoError) as exc_info:
        client.parse_memo(b"\xff\xfeCANARY")
    assert exc_info.value.code == "INVALID_MEMO_SCHEMA"
    assert "CANARY" not in str(exc_info.value)


# ---------------------------------------------------------------------------
# Address validation
# ---------------------------------------------------------------------------


def test_all_fixture_addresses_are_valid_on_testnet() -> None:
    client = MockZcashClient("testnet")
    for address in FIXTURE_PAYOUT_ADDRESSES.values():
        assert client.validate_shielded_address(address)
    for address in FIXTURE_MARKET_ADDRESSES.values():
        assert client.validate_shielded_address(address)
    assert len(set(FIXTURE_PAYOUT_ADDRESSES.values())) == 4
    assert not client.validate_shielded_address(FIXTURE_MAINNET_ADDRESS)

    mainnet_client = RealZcashClient("mainnet")
    assert mainnet_client.validate_shielded_address(FIXTURE_MAINNET_ADDRESS)
    assert not mainnet_client.validate_shielded_address(VALID_ADDRESS)


@pytest.mark.parametrize(
    "bad_address",
    [
        "",
        "   ",
        "utest1",
        "utest1invalid",
        "t1transparentaddress",
        "ztestsapling1saplingaddress",
        "utest1" + "q" * 140,
        " " + VALID_ADDRESS,
        VALID_ADDRESS + " ",
        VALID_ADDRESS.upper(),
        FIXTURE_MAINNET_ADDRESS,
    ],
)
def test_invalid_shielded_addresses_are_rejected(bad_address: str) -> None:
    assert not MockZcashClient("testnet").validate_shielded_address(bad_address)


# ---------------------------------------------------------------------------
# Adapters and factory
# ---------------------------------------------------------------------------


def test_mock_market_addresses_are_deterministic_and_valid() -> None:
    client = MockZcashClient()
    for market_id in ("astana-minus20-jan-2027", "kz-rate-cut-q1-2027", "zec-above-100-2026"):
        first = client.get_market_address(market_id)
        assert first == client.get_market_address(market_id)
        assert client.validate_shielded_address(first)
    unknown = client.get_market_address("some-other-market")
    assert unknown == client.get_market_address("some-other-market")
    assert client.validate_shielded_address(unknown)
    assert asyncio.run(client.observe_deposits()) == []


def test_mock_create_simulated_deposit_round_trips_through_shared_parser() -> None:
    client = MockZcashClient()
    deposit = client.create_simulated_deposit(
        market_id="zec-above-100-2026",
        side="YES",
        amount_zats=50_000_000,
        payout_addr=FIXTURE_PAYOUT_ADDRESSES["A"],
        min_confirmations=2,
    )
    assert re.fullmatch(r"sim-[0-9a-f]{32}", deposit.txid)
    assert deposit.confirmations == 2
    assert deposit.amount_zats == 50_000_000
    assert deposit.source == "simulated"
    parsed = client.parse_memo(deposit.memo)
    assert parsed.market_id == "zec-above-100-2026"
    assert parsed.side == "YES"
    assert parsed.payout_addr == FIXTURE_PAYOUT_ADDRESSES["A"]

    second = client.create_simulated_deposit(
        "astana-minus20-jan-2027", "NO", 1, FIXTURE_PAYOUT_ADDRESSES["C"]
    )
    assert second.txid != deposit.txid
    assert second.confirmations == 1


def test_mock_create_simulated_deposit_rejects_invalid_inputs() -> None:
    client = MockZcashClient()
    with pytest.raises(MemoError) as side_exc:
        client.create_simulated_deposit("zec-above-100-2026", "yes", 10, VALID_ADDRESS)
    assert side_exc.value.code == "INVALID_SIDE"

    with pytest.raises(MemoError) as addr_exc:
        client.create_simulated_deposit("zec-above-100-2026", "YES", 10, "t1CANARY")
    assert addr_exc.value.code == "INVALID_PAYOUT_ADDRESS"
    assert "CANARY" not in str(addr_exc.value)

    for bad_amount in (0, -1, True, 1.5, "10"):
        with pytest.raises(ValueError):
            client.create_simulated_deposit("zec-above-100-2026", "YES", bad_amount, VALID_ADDRESS)  # type: ignore[arg-type]

    with pytest.raises(ValueError):
        client.create_simulated_deposit(
            "zec-above-100-2026", "YES", 10, VALID_ADDRESS, min_confirmations=0
        )


def test_real_adapter_fails_closed_and_never_fabricates_deposits() -> None:
    client = RealZcashClient()
    assert client.backend_status == "not_implemented"
    with pytest.raises(ZcashBackendUnavailable):
        client.get_market_address("zec-above-100-2026")
    with pytest.raises(ZcashBackendUnavailable):
        asyncio.run(client.observe_deposits())

    # Shared memo validation still works without any network call.
    assert client.parse_memo(VALID_MEMO).side == "YES"

    configured = RealZcashClient(market_addresses={"zec-above-100-2026": VALID_ADDRESS})
    assert configured.get_market_address("zec-above-100-2026") == VALID_ADDRESS
    with pytest.raises(ZcashBackendUnavailable):
        configured.get_market_address("unknown-market")

    with pytest.raises(ZcashBackendUnavailable):
        RealZcashClient(market_addresses={"m": "t1CANARY"}).get_market_address("m")

    unavailable = RealZcashClient(lightwalletd_url="http://127.0.0.1:9067")
    assert unavailable.backend_status == "unavailable"
    with pytest.raises(ZcashBackendUnavailable):
        asyncio.run(unavailable.observe_deposits())


def test_factory_switches_by_mode_and_rejects_unknown_mode() -> None:
    assert isinstance(build_zcash_client("simulated"), MockZcashClient)
    assert isinstance(build_zcash_client("real"), RealZcashClient)
    with pytest.raises(ValueError):
        build_zcash_client("mock")
    with pytest.raises(ValueError):
        MockZcashClient("regtest")
