"""Fake-CLI tests for the optional zcash-devtool wallet adapter and real payout worker."""

from __future__ import annotations

import asyncio
import json
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from app.db import connect, init_db
from app.models import CreateMarketRequest
from app.services.markets import create_market, get_market_detail
from app.services.resolve import get_admin_payout_queue, resolve_market
from app.services.wallet_worker import build_payout_memo, run_wallet_cycle
from app.zcash_client import FIXTURE_PAYOUT_ADDRESSES, build_zcash_client
from app.zcash_wallet import DevtoolWallet, parse_list_tx_outputs, zec_string_to_zats

FAKE_CLI_SOURCE = r'''
import json
import os
import sys
from pathlib import Path

state_path = Path(os.environ["FAKE_WALLET_STATE"])
state = json.loads(state_path.read_text(encoding="utf-8"))
args = sys.argv[1:]
if not args or args[0] != "wallet":
    print("bad invocation", file=sys.stderr)
    sys.exit(2)
cmd = args[3]
rest = args[4:]
state.setdefault("commands", []).append([cmd, *rest])


def save():
    state_path.write_text(json.dumps(state), encoding="utf-8")


def zec(zats):
    return f"{zats // 100000000:3d}.{zats % 100000000:08d} TAZ"


if cmd == "get-info":
    print(json.dumps({
        "server_uri": state.get("server_uri", "https://testnet.zec.rocks:443"),
        "chain_name": "test",
        "chain_tip_height": state.get("tip", 100),
    }))
elif cmd == "sync":
    pass
elif cmd == "list-addresses":
    print("Account 00000000-0000-0000-0000-000000000001")
    print("     Default Address: " + state["address"])
elif cmd == "balance":
    spendable = int(state.get("spendable", 0))
    print(json.dumps({
        "total": spendable,
        "sapling_spendable": 0,
        "orchard_spendable": spendable,
        "ironwood_spendable": 0,
        "transparent_spendable": 0,
        "pq_spendable": 0,
        "chain_tip_height": state.get("tip", 100),
    }))
elif cmd == "list-tx":
    lines = ["Transactions:"]
    for item in state.get("deposits", []):
        lines.extend([
            item["txid"],
            f"     Mined: {item['mined_height']} (2026-12-20 00:00:00 +00:00:00)",
            "    Amount:   0.00000000 TAZ",
            "  Fee paid: Unknown",
            "  Sent 0 notes, received 1 notes, 1 memos",
            "  Output 0 (Orchard)",
            "    Value: " + zec(item["value_zats"]),
            "    Received by account: acct (zpoly)",
            "    To: " + state.get("market_address", state["address"]),
            '    Memo: Memo::Text("' + item["memo"] + '")',
        ])
        if item.get("with_change"):
            lines.extend([
                "  Output 1 (Orchard)",
                "    Value: " + zec(5000000) + " (Change)",
            ])
    for item in state.get("sent", []):
        lines.extend([
            item["txid"],
            f"     Mined: {item.get('mined_height', state.get('tip', 100))} (2026-12-20 00:00:00 +00:00:00)",
            "    Amount:   -0.01000000 TAZ",
            "  Fee paid:   0.00010000 TAZ",
            "  Sent 1 notes, received 0 notes, 1 memos",
            "  Output 0 (Orchard)",
            "    Value: " + zec(item["value_zats"]),
            "    Sent from account: acct (zpoly)",
            "    To: " + item["address"],
            '    Memo: Memo::Text("' + item["memo"] + '")',
        ])
    print("\n".join(lines))
elif cmd == "send":
    if state.get("fail_send"):
        print("send failed", file=sys.stderr)
        sys.exit(1)
    def opt(name):
        return rest[rest.index(name) + 1] if name in rest else None
    value = int(opt("--value"))
    address = opt("--address")
    memo = opt("--memo") or ""
    counter = len(state.get("sent", [])) + 1
    txid = state.get("send_txid") or f"{counter:064x}"
    state.setdefault("sent", []).append({
        "txid": txid,
        "address": address,
        "value_zats": value,
        "memo": memo,
        "mined_height": state.get("tip", 100),
    })
    state["spendable"] = int(state.get("spendable", 0)) - value - 10000
    save()
    print("Creating transaction...")
    print("Proposed transfer:")
    print("Sending 1 transaction(s)...")
    print(txid)
else:
    print("unknown command", file=sys.stderr)
    sys.exit(2)
save()
'''


def _write_fake_cli(tmp_path: Path) -> Path:
    script = tmp_path / "fake_wallet_cli.py"
    script.write_text(FAKE_CLI_SOURCE, encoding="utf-8")
    return script


def _write_state(path: Path, state: dict[str, Any]) -> None:
    path.write_text(json.dumps(state), encoding="utf-8")


def test_parse_list_tx_outputs_and_zec_amount_helpers() -> None:
    assert zec_string_to_zats("0.01000000") == 1_000_000
    assert zec_string_to_zats("2.10000000") == 210_000_000

    memo_json = '{"market_id":"m","side":"YES","payout_addr":"utest1p"}'
    text = f"""Transactions:
{'a' * 64}
     Mined: 100 (2026-12-20 00:00:00 +00:00:00)
    Amount:   0.01000000 TAZ
  Fee paid: Unknown
  Sent 0 notes, received 1 notes, 1 memos
  Output 0 (Orchard)
    Value:   0.01000000 TAZ
    Received by account: acct (zpoly)
    To: utest1example
    Memo: Memo::Text("{memo_json}")
  Output 1 (Orchard)
    Value:   0.00500000 TAZ (Change)
"""
    txns = parse_list_tx_outputs(text)
    assert len(txns) == 1
    assert txns[0]["txid"] == "a" * 64
    assert txns[0]["mined_height"] == 100
    assert len(txns[0]["outputs"]) == 2
    assert txns[0]["outputs"][0]["value_zats"] == 1_000_000
    assert txns[0]["outputs"][0]["received"] is True
    assert txns[0]["outputs"][0]["memo"] == '{"market_id":"m","side":"YES","payout_addr":"utest1p"}'
    assert txns[0]["outputs"][1]["is_change"] is True


def test_wallet_settings_validation(make_settings) -> None:
    base = {
        "zec_mode": "real",
        "admin_token": "real-admin-token",
        "ingest_token": "real-ingest-token",
        "market_shielded_addr": FIXTURE_PAYOUT_ADDRESSES["A"],
        "zcash_wallet_cli": "tools/zcash-devtool.exe",
        "zcash_wallet_dir": "wallet-data/testnet",
        "zcash_wallet_identity": "wallet-data/identity.txt",
    }
    settings = make_settings(**base)
    assert settings.zcash_auto_payouts is True
    assert settings.zcash_wallet_poll_seconds == 20
    assert settings.zcash_payout_fee_reserve_zats == 100_000

    import pytest

    with pytest.raises(ValueError, match="ZCASH_WALLET_CLI requires ZEC_MODE=real"):
        make_settings(**{**base, "zec_mode": "simulated"})
    with pytest.raises(ValueError, match="MARKET_SHIELDED_ADDR is required"):
        make_settings(**{**base, "market_shielded_addr": None})
    with pytest.raises(ValueError, match="ZCASH_WALLET_DIR is required"):
        make_settings(**{**base, "zcash_wallet_dir": ""})
    with pytest.raises(ValueError, match="ZCASH_WALLET_IDENTITY is required"):
        make_settings(**{**base, "zcash_wallet_identity": ""})
    with pytest.raises(ValueError, match="ZCASH_WALLET_POLL_SECONDS"):
        make_settings(**{**base, "zcash_wallet_poll_seconds": 0})
    with pytest.raises(ValueError, match="ZCASH_PAYOUT_FEE_RESERVE_ZATS"):
        make_settings(**{**base, "zcash_payout_fee_reserve_zats": -1})


def test_fake_cli_deposit_ingest_and_auto_payout(tmp_path: Path, make_settings, monkeypatch, caplog) -> None:
    market_addr = FIXTURE_PAYOUT_ADDRESSES["A"]
    payout_addr = FIXTURE_PAYOUT_ADDRESSES["D"]
    cli = _write_fake_cli(tmp_path)
    state_path = tmp_path / "fake-state.json"
    monkeypatch.setenv("FAKE_WALLET_STATE", str(state_path))
    settings = make_settings(
        zec_mode="real",
        admin_token="real-admin-token",
        ingest_token="real-ingest-token",
        seed_demo_markets=False,
        market_shielded_addr=market_addr,
        min_confirmations=2,
        zcash_wallet_cli=str(cli),
        zcash_wallet_dir=str(tmp_path / "wallet"),
        zcash_wallet_identity=str(tmp_path / "identity.txt"),
        zcash_wallet_server="testnet.zec.rocks:443",
        zcash_auto_payouts=True,
        zcash_wallet_poll_seconds=1,
        zcash_payout_fee_reserve_zats=100_000,
    )
    wallet = DevtoolWallet(
        cli_path=settings.zcash_wallet_cli,
        wallet_dir=settings.zcash_wallet_dir,
        identity_path=settings.zcash_wallet_identity,
        server=settings.zcash_wallet_server,
        min_confirmations=settings.min_confirmations,
    )
    client = build_zcash_client(
        "real",
        "testnet",
        market_shielded_addr=market_addr,
        wallet=wallet,
    )
    assert client.backend_status == "ok"
    memo = client.build_memo("real-demo", "YES", payout_addr)
    receipt_memo = "faucet receipt"
    txid = "b" * 64
    initial_state = {
        "address": market_addr,
        "market_address": market_addr,
        "tip": 101,
        "spendable": 10_000_000,
        "deposits": [
            {"txid": txid, "mined_height": 101, "value_zats": 1_000_000, "memo": memo, "with_change": True},
            {"txid": "c" * 64, "mined_height": 101, "value_zats": 500_000, "memo": receipt_memo},
        ],
        "sent": [],
    }
    _write_state(state_path, initial_state)

    async def scenario() -> None:
        await init_db(settings.database_path)
        conn = await connect(settings.database_path)
        try:
            assert await wallet.get_address() == market_addr
            assert await wallet.get_tip_height() == 101
            assert await wallet.get_spendable_zats() == 10_000_000
            await wallet.sync()
            deposits = await client.observe_deposits()
            assert [d.txid for d in deposits] == [txid, "c" * 64]
            assert deposits[0].confirmations == 1
            assert deposits[0].amount_zats == 1_000_000
            assert deposits[0].source == "live"

            req = CreateMarketRequest(
                id="real-demo",
                question="Will the testnet demo work?",
                description="fake wallet integration test",
                closes_at=datetime(2030, 1, 1, tzinfo=timezone.utc),
            )
            created = await create_market(conn, req, "real", client)
            assert created["shielded_address"] == market_addr

            # Confirmations=1 < MIN_CONFIRMATIONS=2: nothing credited yet.
            cycle = await run_wallet_cycle(settings.database_path, settings, client, wallet)
            assert cycle["ingested"] == 0
            detail = await get_market_detail(conn, "real-demo")
            assert detail["recent_bets"] == []
            assert detail["market"]["yes_pool_zatoshi"] == 0

            # One more block: deposit meets min confirmations; faucet receipt memo is ignored.
            initial_state["tip"] = 102
            _write_state(state_path, initial_state)
            cycle = await run_wallet_cycle(settings.database_path, settings, client, wallet)
            assert cycle["ingested"] == 1
            detail = await get_market_detail(conn, "real-demo")
            assert detail["market"]["yes_pool_zatoshi"] == 1_000_000
            assert len(detail["recent_bets"]) == 1
            assert detail["recent_bets"][0]["side"] == "YES"

            resolved = await resolve_market(conn, "real-demo", "YES", "real")
            assert resolved["payout_summary"]["pending_job_count"] == 1
            assert resolved["payout_summary"]["distributed_tx_count"] == 0

            cycle = await run_wallet_cycle(settings.database_path, settings, client, wallet)
            assert cycle["paid"] == 1
            summary = await get_admin_payout_queue(conn, "real-demo", backend_status=client.backend_status)
            assert summary["payout_summary"]["distribution_mode"] == "pending_real"
            assert summary["payout_summary"]["distributed_tx_count"] == 1
            assert summary["payout_summary"]["pending_job_count"] == 0
            assert summary["payout_summary"]["total_distributed_zatoshi"] == 1_000_000
            assert len(summary["payouts"]) == 1
            payout = summary["payouts"][0]
            assert payout["status"] == "PAID"
            assert payout["payout_addr"] == payout_addr
            assert len(payout["payout_txid"]) == 64
            assert payout["settled_at"]

            state = json.loads(state_path.read_text(encoding="utf-8"))
            send_calls = [c for c in state["commands"] if c[0] == "send"]
            assert len(send_calls) == 1
            send_args = send_calls[0]
            assert "--address" in send_args and send_args[send_args.index("--address") + 1] == payout_addr
            assert send_args[send_args.index("--value") + 1] == "1000000"
            assert send_args[send_args.index("-i") + 1] == settings.zcash_wallet_identity
            assert "--memo" in send_args
            expected_memo = build_payout_memo("real-demo", payout["id"], payout_addr)
            assert send_args[send_args.index("--memo") + 1] == expected_memo
            assert state["sent"][0]["memo"] == expected_memo

            # Re-running the cycle does not double-pay.
            cycle = await run_wallet_cycle(settings.database_path, settings, client, wallet)
            assert cycle["paid"] == 0
            state_after = json.loads(state_path.read_text(encoding="utf-8"))
            assert len([c for c in state_after["commands"] if c[0] == "send"]) == 1

            # A prior broadcast can be recovered by its payout memo without sending twice.
            found = await wallet.find_payout_tx(expected_memo)
            assert found == payout["payout_txid"]
        finally:
            await conn.close()

    caplog.set_level(logging.DEBUG, logger="zpoly")
    asyncio.run(scenario())
    for canary in (memo, receipt_memo, payout_addr, market_addr, txid):
        assert canary not in caplog.text


def test_fake_cli_insufficient_balance_leaves_payout_pending(tmp_path: Path, make_settings, monkeypatch) -> None:
    market_addr = FIXTURE_PAYOUT_ADDRESSES["B"]
    payout_addr = FIXTURE_PAYOUT_ADDRESSES["C"]
    cli = _write_fake_cli(tmp_path)
    state_path = tmp_path / "fake-state.json"
    monkeypatch.setenv("FAKE_WALLET_STATE", str(state_path))
    settings = make_settings(
        zec_mode="real",
        admin_token="real-admin-token",
        ingest_token="real-ingest-token",
        seed_demo_markets=False,
        market_shielded_addr=market_addr,
        zcash_wallet_cli=str(cli),
        zcash_wallet_dir=str(tmp_path / "wallet"),
        zcash_wallet_identity=str(tmp_path / "identity.txt"),
        zcash_wallet_server="testnet.zec.rocks:443",
        zcash_auto_payouts=True,
        zcash_payout_fee_reserve_zats=100_000,
    )
    wallet = DevtoolWallet(
        cli_path=settings.zcash_wallet_cli,
        wallet_dir=settings.zcash_wallet_dir,
        identity_path=settings.zcash_wallet_identity,
        server=settings.zcash_wallet_server,
    )
    client = build_zcash_client("real", market_shielded_addr=market_addr, wallet=wallet)
    txid = "d" * 64
    state = {
        "address": market_addr,
        "market_address": market_addr,
        "tip": 200,
        "spendable": 0,
        "deposits": [
            {
                "txid": txid,
                "mined_height": 199,
                "value_zats": 500_000,
                "memo": client.build_memo("low-balance", "NO", payout_addr),
            }
        ],
        "sent": [],
    }
    _write_state(state_path, state)

    async def scenario() -> None:
        await init_db(settings.database_path)
        conn = await connect(settings.database_path)
        try:
            req = CreateMarketRequest(
                id="low-balance",
                question="Pending until funded?",
                closes_at=datetime(2030, 1, 1, tzinfo=timezone.utc),
            )
            await create_market(conn, req, "real", client)
            cycle = await run_wallet_cycle(settings.database_path, settings, client, wallet)
            assert cycle["ingested"] == 1
            await resolve_market(conn, "low-balance", "NO", "real")

            cycle = await run_wallet_cycle(settings.database_path, settings, client, wallet)
            assert cycle["paid"] == 0
            queue = await get_admin_payout_queue(conn, "low-balance")
            assert queue["payouts"][0]["status"] == "PENDING"
            state_now = json.loads(state_path.read_text(encoding="utf-8"))
            assert [c for c in state_now["commands"] if c[0] == "send"] == []

            state["spendable"] = 2_000_000
            _write_state(state_path, state)
            cycle = await run_wallet_cycle(settings.database_path, settings, client, wallet)
            assert cycle["paid"] == 1
            queue = await get_admin_payout_queue(conn, "low-balance")
            assert queue["payouts"][0]["status"] == "PAID"
        finally:
            await conn.close()

    asyncio.run(scenario())
