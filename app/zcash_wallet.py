"""Optional local Zcash Testnet wallet adapter backed by the zcash-devtool CLI.

This module is intentionally HTTP-free: it shells out to a locally installed wallet binary and
parses only machine-readable/safe fields. It never logs memos, addresses, keys, or raw CLI output.
"""

from __future__ import annotations

import asyncio
import json
import re
import shutil
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

ZAT_PER_ZEC = 100_000_000
TXID_RE = re.compile(r"^[0-9a-f]{64}$")
ZEC_AMOUNT_RE = re.compile(r"^(-?)(\d+)\.(\d{8})$")
DEFAULT_MIN_CONFIRMATIONS = 1
DEFAULT_SYNC_TIMEOUT = 300.0
DEFAULT_SEND_TIMEOUT = 600.0


class WalletError(RuntimeError):
    """Safe wallet failure carrying a stable code and non-sensitive message."""

    def __init__(self, code: str, message: str) -> None:
        self.code = code
        self.message = message
        super().__init__(f"{code}: {message}")


@dataclass(frozen=True)
class WalletDeposit:
    """One confirmed incoming shielded note decrypted by the wallet."""

    txid: str
    mined_height: int
    amount_zats: int
    memo: str
    confirmations: int


def zec_string_to_zats(text: str) -> int:
    """Parse an 8-decimal ZEC string into integer zatoshi without floats."""

    cleaned = text.strip().lstrip("+")
    match = ZEC_AMOUNT_RE.fullmatch(cleaned)
    if not match:
        raise ValueError("invalid ZEC amount")
    sign, whole, frac = match.groups()
    value = int(whole) * ZAT_PER_ZEC + int(frac)
    return -value if sign == "-" else value


def parse_list_tx_outputs(text: str) -> list[dict[str, Any]]:
    """Parse ``zcash-devtool wallet list-tx`` text output into transaction/output records."""

    transactions: list[dict[str, Any]] = []
    current_tx: dict[str, Any] | None = None
    current_output: dict[str, Any] | None = None

    for raw_line in text.splitlines():
        line = raw_line.rstrip("\r\n")
        stripped = line.strip()
        if TXID_RE.fullmatch(stripped):
            current_tx = {"txid": stripped, "mined_height": None, "outputs": []}
            transactions.append(current_tx)
            current_output = None
            continue
        if current_tx is None:
            continue

        match = re.match(r"^\s+Mined:\s+(\d+)\b", line)
        if match:
            current_tx["mined_height"] = int(match.group(1))
            continue

        match = re.match(r"^\s+Output\s+(\d+)\s+\(([^)]+)\)\s*$", line)
        if match:
            current_output = {
                "index": int(match.group(1)),
                "pool": match.group(2),
                "value_zats": None,
                "is_change": False,
                "received": False,
                "sent": False,
                "to": None,
                "memo": None,
            }
            current_tx["outputs"].append(current_output)
            continue
        if current_output is None:
            continue

        match = re.match(r"^\s+Value:\s+(-?\d+\.\d{8})\s+\S+(.*)$", line)
        if match:
            try:
                current_output["value_zats"] = zec_string_to_zats(match.group(1))
            except ValueError:
                current_output["value_zats"] = None
            extra = match.group(2)
            if "(Change)" in extra or "(Wallet Internal Transfer)" in extra:
                current_output["is_change"] = True
            continue

        if re.match(r"^\s+Received by account:", line):
            current_output["received"] = True
            continue
        if re.match(r"^\s+Sent from account:", line):
            current_output["sent"] = True
            continue

        match = re.match(r"^\s+To:\s*(.+?)\s*$", line)
        if match:
            current_output["to"] = match.group(1)
            continue

        if line.startswith("    Memo: "):
            rest = line[len("    Memo: "):]
            if rest.startswith('Memo::Text("') and rest.endswith('")'):
                current_output["memo"] = rest[len('Memo::Text("'):-2]
            else:
                current_output["memo"] = None

    return transactions


class DevtoolWallet:
    """Async wrapper around a local zcash-devtool wallet directory."""

    def __init__(
        self,
        cli_path: str,
        wallet_dir: str,
        identity_path: str,
        *,
        server: str = "zecrocks",
        min_confirmations: int = DEFAULT_MIN_CONFIRMATIONS,
        sync_timeout: float = DEFAULT_SYNC_TIMEOUT,
        send_timeout: float = DEFAULT_SEND_TIMEOUT,
    ) -> None:
        if not isinstance(cli_path, str) or not cli_path.strip():
            raise ValueError("ZCASH_WALLET_CLI must be a non-empty path")
        cli = cli_path.strip()
        resolved = Path(cli)
        if resolved.suffix.lower() == ".py":
            if not resolved.is_file():
                raise ValueError("ZCASH_WALLET_CLI executable not found")
            self._cli_prefix = [sys.executable, str(resolved)]
        elif resolved.is_file():
            self._cli_prefix = [str(resolved)]
        else:
            which = shutil.which(cli)
            if not which:
                raise ValueError("ZCASH_WALLET_CLI executable not found")
            self._cli_prefix = [which]
        if not isinstance(wallet_dir, str) or not wallet_dir.strip():
            raise ValueError("ZCASH_WALLET_DIR must be a non-empty path")
        if not isinstance(identity_path, str) or not identity_path.strip():
            raise ValueError("ZCASH_WALLET_IDENTITY must be a non-empty path")
        if not isinstance(server, str) or not server.strip():
            raise ValueError("ZCASH_WALLET_SERVER must be a non-empty string")
        if isinstance(min_confirmations, bool) or not isinstance(min_confirmations, int) or min_confirmations < 1:
            raise ValueError("min_confirmations must be a positive integer")
        self.wallet_dir = wallet_dir.strip()
        self.identity_path = identity_path.strip()
        self.server = server.strip()
        self.min_confirmations = min_confirmations
        self.sync_timeout = sync_timeout
        self.send_timeout = send_timeout
        self._lock = asyncio.Lock()

    async def _run(self, args: list[str], *, timeout: float, stdin_text: str | None = None) -> str:
        command = [*self._cli_prefix, "wallet", "-w", self.wallet_dir, *args]
        try:
            process = await asyncio.create_subprocess_exec(
                *command,
                stdin=asyncio.subprocess.PIPE if stdin_text is not None else asyncio.subprocess.DEVNULL,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
        except OSError:
            raise WalletError("WALLET_CLI_UNAVAILABLE", "zcash wallet CLI could not be started") from None
        try:
            stdout, _stderr = await asyncio.wait_for(
                process.communicate(stdin_text.encode("utf-8") if stdin_text is not None else None),
                timeout=timeout,
            )
        except asyncio.TimeoutError:
            process.kill()
            await process.wait()
            raise WalletError("WALLET_TIMEOUT", "zcash wallet command timed out") from None
        except asyncio.CancelledError:
            process.kill()
            await process.wait()
            raise
        if process.returncode != 0:
            raise WalletError(
                "WALLET_COMMAND_FAILED",
                f"zcash wallet command failed (exit {process.returncode})",
            )
        return stdout.decode("utf-8", errors="replace")

    async def _get_tip_height_locked(self) -> int:
        output = await self._run(["get-info", "-s", self.server], timeout=self.sync_timeout)
        for line in reversed(output.splitlines()):
            line = line.strip()
            if not line.startswith("{"):
                continue
            try:
                info = json.loads(line)
            except json.JSONDecodeError:
                continue
            height = info.get("chain_tip_height")
            if isinstance(height, int) and not isinstance(height, bool) and height >= 0:
                return height
        raise WalletError("WALLET_INFO_UNAVAILABLE", "wallet server info did not include a chain tip height")

    async def get_tip_height(self) -> int:
        async with self._lock:
            return await self._get_tip_height_locked()

    async def sync(self) -> None:
        async with self._lock:
            await self._run(
                ["sync", "--enhance", "-s", self.server],
                timeout=self.sync_timeout,
            )

    async def get_address(self) -> str:
        async with self._lock:
            output = await self._run(["list-addresses"], timeout=self.sync_timeout)
        for line in output.splitlines():
            match = re.search(r"Default Address:\s*(utest1[0-9a-z]+)", line)
            if match:
                return match.group(1)
        raise WalletError("WALLET_ADDRESS_NOT_FOUND", "wallet did not report a default testnet address")

    async def get_spendable_zats(self, min_confirmations: int | None = None) -> int:
        confirmations = self.min_confirmations if min_confirmations is None else min_confirmations
        if isinstance(confirmations, bool) or not isinstance(confirmations, int) or confirmations < 1:
            raise ValueError("min_confirmations must be a positive integer")
        async with self._lock:
            output = await self._run(
                ["balance", "--json", "--min-confirmations", str(confirmations)],
                timeout=self.sync_timeout,
            )
        for line in reversed(output.splitlines()):
            line = line.strip()
            if not line.startswith("{"):
                continue
            try:
                balance = json.loads(line)
            except json.JSONDecodeError:
                continue
            keys = (
                "sapling_spendable",
                "orchard_spendable",
                "ironwood_spendable",
                "transparent_spendable",
                "pq_spendable",
            )
            values = [balance.get(key) for key in keys]
            if all(isinstance(value, int) and not isinstance(value, bool) and value >= 0 for value in values):
                return sum(values)
        raise WalletError("WALLET_BALANCE_UNAVAILABLE", "wallet balance output was unavailable")

    async def observe_deposits(self) -> list[WalletDeposit]:
        """Return mined incoming external outputs with text memos and computed confirmations."""

        async with self._lock:
            tip_height = await self._get_tip_height_locked()
            output = await self._run(["list-tx"], timeout=self.sync_timeout)

        deposits: list[WalletDeposit] = []
        seen_txids: set[str] = set()
        for tx in parse_list_tx_outputs(output):
            txid = tx["txid"]
            mined_height = tx["mined_height"]
            if not isinstance(mined_height, int) or txid in seen_txids:
                continue
            for out in tx["outputs"]:
                if out["is_change"] or not out["received"] or out["sent"]:
                    continue
                value = out["value_zats"]
                memo = out["memo"]
                if not isinstance(value, int) or value <= 0 or not isinstance(memo, str) or not memo.strip():
                    continue
                confirmations = max(0, tip_height - mined_height + 1)
                deposits.append(
                    WalletDeposit(
                        txid=txid,
                        mined_height=mined_height,
                        amount_zats=value,
                        memo=memo,
                        confirmations=confirmations,
                    )
                )
                seen_txids.add(txid)
                break
        return deposits

    async def send_payout(
        self,
        payout_addr: str,
        amount_zats: int,
        *,
        memo: str | None = None,
        min_confirmations: int | None = None,
    ) -> str:
        if not isinstance(payout_addr, str) or not payout_addr.strip():
            raise ValueError("payout_addr must not be empty")
        if isinstance(amount_zats, bool) or not isinstance(amount_zats, int) or amount_zats <= 0:
            raise ValueError("amount_zats must be a positive integer")
        confirmations = self.min_confirmations if min_confirmations is None else min_confirmations
        if isinstance(confirmations, bool) or not isinstance(confirmations, int) or confirmations < 1:
            raise ValueError("min_confirmations must be a positive integer")
        args = [
            "send",
            "-i",
            self.identity_path,
            "--address",
            payout_addr,
            "--value",
            str(amount_zats),
            "-s",
            self.server,
            "--min-confirmations",
            str(confirmations),
        ]
        if memo:
            args.extend(["--memo", memo])
        async with self._lock:
            output = await self._run(args, timeout=self.send_timeout)
        txids = [line.strip() for line in output.splitlines() if TXID_RE.fullmatch(line.strip())]
        if not txids:
            raise WalletError("WALLET_SEND_NO_TXID", "wallet send did not report a transaction id")
        return txids[-1]

    async def find_payout_tx(self, payout_memo: str) -> str | None:
        """Recover a prior broadcast payout txid by matching its text memo in wallet history."""

        if not isinstance(payout_memo, str) or not payout_memo:
            return None
        async with self._lock:
            output = await self._run(["list-tx"], timeout=self.sync_timeout)
        for tx in reversed(parse_list_tx_outputs(output)):
            if not isinstance(tx["mined_height"], int):
                continue
            for out in tx["outputs"]:
                if out["sent"] and not out["is_change"] and out["memo"] == payout_memo:
                    return str(tx["txid"])
        return None
