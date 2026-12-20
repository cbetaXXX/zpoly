"""Zcash adapter boundary: memo parsing, address validation, mock and fail-closed real clients."""

from __future__ import annotations

import json
import uuid
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any, Literal

from pydantic import ValidationError

from app.models import MEMO_MAX_BYTES, MemoPayload

_BECH32_CHARSET = "qpzry9x8gf2tvdw0s3jn54khce6mua7l"
_BECH32M_CONST = 0x2BC830A3
_GENERATOR = (0x3B6A57B2, 0x26508E6D, 0x1EA119FA, 0x3D4233DD, 0x2A1462B3)
_NETWORK_HRP: dict[str, str] = {"testnet": "utest", "mainnet": "u"}
_MEMO_KEYS = frozenset({"market_id", "side", "payout_addr"})

# Testnet unified addresses derived from the Zcash unified-address test vectors
# (same UA payloads, re-encoded with the testnet HRP "utest"). Valid Bech32m + HRP.
FIXTURE_PAYOUT_ADDRESSES: dict[str, str] = {
    "A": "utest1l8xunezsvhq8fgzfl7404m450nwnd76zshscn6nfys7vyz2ywyh4cc5daaq0c7q2su5lqfh23sp7fkf3kt27ve5948mzpfdvckzaect2jtte308mkwlycj2u0eac077wu70vqrc6tw6",
    "B": "utest1fl5mprj0t9p4jg92hjjy8q5myvwc60c9wv0xachauqpn3c3k4xwzlaueafq27dcg7tzzzaz5jl8tyj93wgs983y0jq0qfhzu6n4r8rakpv5f4gg2lrw4z6pyqqcrcqx04d38y8jf862",
    "C": "utest1qxqf8ctkxlsdh7xdcgkdtyw4mku7dxma8tsz45xd6ttgs322gdk7kazg3sdn52z7na3tzcrzf7lt3xrdtfp9d4pccderalchvvxk8hghduxrky5guzqlw65fmgp6x7aj4k8v5fhen5a",
    "D": "utest1pg2aaph7jp8rpf6yhsza25722sg5fcn3vaca6ze27hqjw7jvvhhuxkpcg0ge9xh6drsgdkda8qjq5chpehkcpxf87rnjryjqwymdheptpvnljqqrjqzjwkc2ma6hcq666kgwfytxwac8eyex6ndgr6ezte66706e3vaqrd25dzvzkc69kw0jgywtd0cmq52q5lkw6uh7hyvzj2u6xu5",
}

FIXTURE_MARKET_ADDRESSES: dict[str, str] = {
    "astana-minus20-jan-2027": "utest19mzuf4l37ny393m59v4mxx4t3uyxkh7qpqjdfvlfk9f504cv9w4fpl7cql0kqvssz8jay8mgl8lnrtvg6yzh9pranjj963acc3h2z2qt7007du0lsmdf862dyy40c3wmt0kq35k5z836tfljgzsqtdsccchayfjpygqzkx24l77ga3ngfgskqddyepz8we7ny4ggmt7q48cgvjefwhs",
    "kz-rate-cut-q1-2027": "utest1mtxw5nras5glkxz093282sv3n2h8qs7cpxcmmaxj96vtzjzl6rmdaxs4e9es7mxwmd0h3k5wz3ce4ll5g4jz2pn9su4pufq74pxhp4t235n6j7aed3hh8ss7pf3sekf7apsf6vtg84ue5zcq2k9q3xv5yth3q50fu4czdm8sn8q4de3m5k76g2vwwyjsf50hqfxgmwxqxu0rs70hx8u",
    "zec-above-100-2026": "utest1ay3aawlldjrmxqnjf5medr5ma6p3acnet464ht8lmwplq5cd3ugytcmlf96rrmtgwldc75x94qn4n8pgen36y8tywlq6yjk7lkf3fa8wzjrav8z2xpxqnrnmjxh8tmz6jhfh425t7f3vy6p4pd3zmqayq49efl2c4xydc0gszgzqx3jx",
    "__default__": "utest19a4vmx7ysmtavmnaz4d2dgl9pyshexw35rl5ezg5dkkxktg08p42lng7kf9hqtn2fhr63qzyhe8gtnvgtfl9yvne46x6zfzwgedx7c0chnrxty0k5r5qqph8k02zs8e3keul9vj8myju7rvqgjaysa9kt0fucxpzuky6kf0pjgu45tqp",
}

# One valid mainnet unified address for network-mismatch tests.
FIXTURE_MAINNET_ADDRESS = (
    "u1l8xunezsvhq8fgzfl7404m450nwnd76zshscn6nfys7vyz2ywyh4cc5daaq0c7q2su5lqfh23sp7fkf3kt27ve5948mzpfdvckzaect2jtte308mkwlycj2u0eac077wu70vqcetkxf"
)


class MemoError(ValueError):
    """Safe memo validation error (stable code + static message, never echoes input)."""

    def __init__(self, code: str, message: str) -> None:
        self.code = code
        self.message = message
        super().__init__(f"{code}: {message}")


class ZcashBackendUnavailable(RuntimeError):
    """Raised by the fail-closed real adapter stub."""


@dataclass(frozen=True)
class ObservedDeposit:
    txid: str
    confirmations: int
    amount_zats: int
    memo: str
    source: Literal["simulated", "live"]


class _DuplicateKeyError(ValueError):
    pass


def _no_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise _DuplicateKeyError("duplicate key")
        result[key] = value
    return result


def _bech32_polymod(values: list[int]) -> int:
    chk = 1
    for value in values:
        top = chk >> 25
        chk = ((chk & 0x1FFFFFF) << 5) ^ value
        for i in range(5):
            if (top >> i) & 1:
                chk ^= _GENERATOR[i]
    return chk


def _hrp_expand(hrp: str) -> list[int]:
    return [ord(c) >> 5 for c in hrp] + [0] + [ord(c) & 31 for c in hrp]


def _bech32m_hrp(address: object) -> str | None:
    """Return the HRP if ``address`` is a lowercase, whitespace-free Bech32m string."""

    if not isinstance(address, str) or not address:
        return None
    if address != address.strip() or address != address.lower():
        return None
    if len(address) > 512:
        return None
    pos = address.rfind("1")
    if pos < 1 or pos + 7 > len(address):
        return None
    hrp = address[:pos]
    data_part = address[pos + 1 :]
    if any(ord(c) < 33 or ord(c) > 126 for c in hrp):
        return None
    if any(c not in _BECH32_CHARSET for c in data_part):
        return None
    data = [_BECH32_CHARSET.index(c) for c in data_part]
    if len(data) < 6:
        return None
    if _bech32_polymod(_hrp_expand(hrp) + data) != _BECH32M_CONST:
        return None
    return hrp


class ZcashClient(ABC):
    """Single Zcash boundary. Memo parsing and address checks are shared by all adapters."""

    def __init__(self, network: str = "testnet", *, market_shielded_addr: str | None = None) -> None:
        if network not in _NETWORK_HRP:
            raise ValueError("network must be 'testnet' or 'mainnet'")
        self.network = network
        self._hrp = _NETWORK_HRP[network]
        self._market_shielded_addr: str | None = None
        if market_shielded_addr is not None:
            if not self.validate_shielded_address(market_shielded_addr):
                raise ValueError(
                    "MARKET_SHIELDED_ADDR must be a valid shielded address for the configured network"
                )
            self._market_shielded_addr = market_shielded_addr

    @property
    def market_shielded_addr(self) -> str | None:
        """Optional configured market receiving address (validated on construction)."""

        return self._market_shielded_addr

    def validate_shielded_address(self, address: str) -> bool:
        """True only for a valid Bech32m address with the configured network HRP."""

        return _bech32m_hrp(address) == self._hrp

    def build_memo(self, market_id: str, side: str, payout_addr: str) -> str:
        """Build the canonical compact memo JSON (keys in order, no whitespace)."""

        try:
            payload = MemoPayload.model_validate(
                {"market_id": market_id, "side": side, "payout_addr": payout_addr}
            )
        except ValidationError:
            if side not in ("YES", "NO"):
                raise MemoError("INVALID_SIDE", "side must be YES or NO") from None
            raise MemoError("INVALID_MEMO_SCHEMA", "Memo fields failed schema validation") from None
        if not self.validate_shielded_address(payload.payout_addr):
            raise MemoError(
                "INVALID_PAYOUT_ADDRESS",
                "payout_addr must be a valid shielded address for the configured network",
            )
        memo = json.dumps(payload.model_dump(), separators=(",", ":"), ensure_ascii=False)
        if len(memo.encode("utf-8")) > MEMO_MAX_BYTES:
            raise MemoError("INVALID_MEMO_SCHEMA", f"Memo exceeds {MEMO_MAX_BYTES} bytes")
        return memo

    def parse_memo(self, memo: str | bytes) -> MemoPayload:
        """Strictly parse and validate a shielded bet memo."""

        if isinstance(memo, (bytes, bytearray)):
            raw = bytes(memo)
            if len(raw) > MEMO_MAX_BYTES:
                raise MemoError("INVALID_MEMO_SCHEMA", f"Memo exceeds {MEMO_MAX_BYTES} bytes")
            try:
                text = raw.decode("utf-8")
            except UnicodeDecodeError:
                raise MemoError("INVALID_MEMO_SCHEMA", "Memo must be valid UTF-8 JSON") from None
        elif isinstance(memo, str):
            try:
                raw = memo.encode("utf-8")
            except UnicodeEncodeError:
                raise MemoError("INVALID_MEMO_SCHEMA", "Memo must be valid UTF-8 JSON") from None
            if len(raw) > MEMO_MAX_BYTES:
                raise MemoError("INVALID_MEMO_SCHEMA", f"Memo exceeds {MEMO_MAX_BYTES} bytes")
            text = memo
        else:
            raise MemoError("INVALID_MEMO_SCHEMA", "Memo must be a string or UTF-8 bytes")

        try:
            data = json.loads(text, object_pairs_hook=_no_duplicate_keys)
        except (json.JSONDecodeError, _DuplicateKeyError):
            raise MemoError("INVALID_MEMO_SCHEMA", "Memo must be a valid JSON object") from None

        if not isinstance(data, dict):
            raise MemoError("INVALID_MEMO_SCHEMA", "Memo must be a JSON object")
        if set(data.keys()) != _MEMO_KEYS:
            raise MemoError(
                "INVALID_MEMO_SCHEMA",
                "Memo must contain exactly market_id, side, and payout_addr",
            )
        if any(not isinstance(data[key], str) for key in _MEMO_KEYS):
            raise MemoError("INVALID_MEMO_SCHEMA", "Memo fields must be strings")
        if not data["market_id"].strip():
            raise MemoError("INVALID_MEMO_SCHEMA", "market_id must not be empty")
        if data["side"] not in ("YES", "NO"):
            raise MemoError("INVALID_SIDE", "side must be YES or NO")
        if not data["payout_addr"] or not self.validate_shielded_address(data["payout_addr"]):
            raise MemoError(
                "INVALID_PAYOUT_ADDRESS",
                "payout_addr must be a valid shielded address for the configured network",
            )
        try:
            return MemoPayload.model_validate(data)
        except ValidationError:
            raise MemoError("INVALID_MEMO_SCHEMA", "Memo fields failed schema validation") from None

    @abstractmethod
    def get_market_address(self, market_id: str) -> str:
        """Return the market's receiving shielded address."""

    @abstractmethod
    async def observe_deposits(self) -> list[ObservedDeposit]:
        """Return confirmed deposits observed since the last poll (if supported)."""


class MockZcashClient(ZcashClient):
    """Deterministic simulated adapter for demos and tests."""

    def get_market_address(self, market_id: str) -> str:
        if self._market_shielded_addr is not None:
            return self._market_shielded_addr
        if market_id in FIXTURE_MARKET_ADDRESSES:
            return FIXTURE_MARKET_ADDRESSES[market_id]
        return FIXTURE_MARKET_ADDRESSES["__default__"]

    def create_simulated_deposit(
        self,
        market_id: str,
        side: str,
        amount_zats: int,
        payout_addr: str,
        min_confirmations: int = 1,
    ) -> ObservedDeposit:
        if isinstance(amount_zats, bool) or not isinstance(amount_zats, int) or amount_zats <= 0:
            raise ValueError("amount_zats must be a positive integer")
        if (
            isinstance(min_confirmations, bool)
            or not isinstance(min_confirmations, int)
            or min_confirmations < 1
        ):
            raise ValueError("min_confirmations must be a positive integer")
        memo = self.build_memo(market_id=market_id, side=side, payout_addr=payout_addr)
        # Shared validation: ensure the synthetic deposit obeys the same memo rules as a live one.
        self.parse_memo(memo)
        return ObservedDeposit(
            txid=f"sim-{uuid.uuid4().hex}",
            confirmations=min_confirmations,
            amount_zats=amount_zats,
            memo=memo,
            source="simulated",
        )

    async def observe_deposits(self) -> list[ObservedDeposit]:
        return []


class RealZcashClient(ZcashClient):
    """Fail-closed live adapter stub; never fabricates deposits or makes network calls."""

    def __init__(
        self,
        network: str = "testnet",
        *,
        lightwalletd_url: str = "",
        market_addresses: dict[str, str] | None = None,
        market_shielded_addr: str | None = None,
        wallet: Any | None = None,
    ) -> None:
        super().__init__(network, market_shielded_addr=market_shielded_addr)
        self.lightwalletd_url = lightwalletd_url.strip()
        self._market_addresses = dict(market_addresses or {})
        self.wallet = wallet
        if wallet is not None:
            self.backend_status = "ok"
        else:
            self.backend_status = "not_implemented" if not self.lightwalletd_url else "unavailable"

    def get_market_address(self, market_id: str) -> str:
        if self._market_shielded_addr is not None:
            return self._market_shielded_addr
        address = self._market_addresses.get(market_id)
        if not address:
            raise ZcashBackendUnavailable(
                "RealZcashClient is not implemented in this MVP; supply a configured market address."
            )
        if not self.validate_shielded_address(address):
            raise ZcashBackendUnavailable(
                "Configured market address is not a valid shielded address for this network."
            )
        return address

    async def observe_deposits(self) -> list[ObservedDeposit]:
        if self.wallet is None:
            raise ZcashBackendUnavailable("RealZcashClient is not implemented in this MVP")
        deposits = await self.wallet.observe_deposits()
        return [
            ObservedDeposit(
                txid=deposit.txid,
                confirmations=deposit.confirmations,
                amount_zats=deposit.amount_zats,
                memo=deposit.memo,
                source="live",
            )
            for deposit in deposits
        ]


def build_zcash_client(
    mode: str = "simulated",
    network: str = "testnet",
    *,
    lightwalletd_url: str = "",
    market_addresses: dict[str, str] | None = None,
    market_shielded_addr: str | None = None,
    wallet: Any | None = None,
) -> ZcashClient:
    """Return the adapter for the explicitly configured mode."""

    if mode == "simulated":
        return MockZcashClient(network, market_shielded_addr=market_shielded_addr)
    if mode == "real":
        return RealZcashClient(
            network,
            lightwalletd_url=lightwalletd_url,
            market_addresses=market_addresses,
            market_shielded_addr=market_shielded_addr,
            wallet=wallet,
        )
    raise ValueError("mode must be 'simulated' or 'real'")
