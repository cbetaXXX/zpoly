"""Shared constants, strict request models, and canonical demo fixtures.

All monetary amounts are integer zatoshi (1 ZEC = 100_000_000 zats).
"""

from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, StrictInt, StrictStr, field_validator

ZAT_PER_ZEC = 100_000_000
MEMO_MAX_BYTES = 512
SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9-]{2,63}$")
QUESTION_MAX_LEN = 280
DESCRIPTION_MAX_LEN = 2000
TXID_MAX_LEN = 128
DEFAULT_RECENT_BETS_LIMIT = 10

Side = Literal["YES", "NO"]
MarketStatus = Literal["OPEN", "RESOLVED", "VOID"]
PayoutStatus = Literal["PENDING", "SIMULATED_PAID", "PAID"]
DistributionMode = Literal["simulated", "pending_real"]


class AppError(Exception):
    """Domain error carrying a safe HTTP status, stable code, and safe message."""

    def __init__(self, status_code: int, code: str, message: str) -> None:
        self.status_code = status_code
        self.code = code
        self.message = message
        super().__init__(message)

    def to_dict(self) -> dict[str, dict[str, str]]:
        return {"error": {"code": self.code, "message": self.message}}


class MemoPayload(BaseModel):
    """Strict validation result for a shielded bet memo."""

    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)

    market_id: StrictStr = Field(min_length=1)
    side: Literal["YES", "NO"]
    payout_addr: StrictStr = Field(min_length=1)

    @field_validator("market_id", "payout_addr")
    @classmethod
    def _not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("must not be blank")
        return value


class CreateMarketRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: StrictStr = Field(min_length=3, max_length=64, pattern=SLUG_RE.pattern)
    question: StrictStr = Field(min_length=1, max_length=QUESTION_MAX_LEN)
    description: StrictStr = Field(default="", max_length=DESCRIPTION_MAX_LEN)
    closes_at: datetime
    shielded_address: StrictStr | None = None

    @field_validator("id")
    @classmethod
    def _valid_slug(cls, value: str) -> str:
        if not SLUG_RE.fullmatch(value):
            raise ValueError("id must be a lowercase slug (a-z, 0-9, hyphen; 3-64 chars)")
        return value

    @field_validator("question")
    @classmethod
    def _non_blank_question(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("question must not be blank")
        return value

    @field_validator("closes_at")
    @classmethod
    def _require_timezone(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("closes_at must include timezone information")
        return value.astimezone(timezone.utc)

    @field_validator("shielded_address")
    @classmethod
    def _non_blank_address(cls, value: str | None) -> str | None:
        if value is not None and not value.strip():
            raise ValueError("shielded_address must not be blank")
        return value


class ResolveRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    outcome: Literal["YES", "NO"]


class SimulateBetRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    market_id: StrictStr = Field(min_length=1)
    side: Literal["YES", "NO"]
    amount_zatoshi: StrictInt = Field(gt=0)
    payout_addr: StrictStr = Field(min_length=1)

    @field_validator("market_id", "payout_addr")
    @classmethod
    def _not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("must not be blank")
        return value


class IngestRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    txid: StrictStr = Field(min_length=1, max_length=TXID_MAX_LEN)
    memo: StrictStr
    amount_zatoshi: StrictInt = Field(gt=0)
    confirmations: StrictInt = Field(default=1, ge=0)

    @field_validator("txid")
    @classmethod
    def _non_blank_txid(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("txid must not be blank")
        return value


class RecentBet(BaseModel):
    model_config = ConfigDict(extra="forbid")

    side: Literal["YES", "NO"]
    amount_zatoshi: StrictInt = Field(gt=0)
    created_at: StrictStr


class PayoutSummary(BaseModel):
    model_config = ConfigDict(extra="forbid")

    distribution_mode: DistributionMode
    fee_bps: Literal[0] = 0
    payout_job_count: StrictInt = Field(ge=0)
    distributed_tx_count: StrictInt = Field(ge=0)
    pending_job_count: StrictInt = Field(ge=0)
    total_entitled_zatoshi: StrictInt = Field(ge=0)
    total_distributed_zatoshi: StrictInt = Field(ge=0)
    rounding_dust_zatoshi: StrictInt = Field(ge=0)


class AdminPayout(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: StrictInt = Field(ge=1)
    payout_addr: StrictStr = Field(min_length=1)
    amount_zatoshi: StrictInt = Field(gt=0)
    status: PayoutStatus
    payout_txid: StrictStr | None = None
    created_at: StrictStr
    settled_at: StrictStr | None = None


# Three canonical demo markets (the same fixture is used by startup seeding and scripts/seed.py).
DEMO_MARKETS: tuple[dict[str, str], ...] = (
    {
        "id": "astana-minus20-jan-2027",
        "question": "Will Astana record -20°C or colder before 31 January 2027?",
        "description": (
            "Resolves YES if an official Astana observation reaches -20°C or lower by "
            "2027-01-31 23:59 UTC+5; otherwise NO."
        ),
        "closes_at": "2027-01-31T18:59:59Z",
    },
    {
        "id": "kz-rate-cut-q1-2027",
        "question": "Will the National Bank of Kazakhstan cut its base rate by 31 March 2027?",
        "description": (
            "Resolves YES if the National Bank of Kazakhstan announces a lower base rate on or "
            "before 2027-03-31; otherwise NO."
        ),
        "closes_at": "2027-03-31T18:59:59Z",
    },
    {
        "id": "zec-above-100-2026",
        "question": "Will ZEC trade above $100 on 31 December 2026?",
        "description": (
            "Resolves YES if ZEC trades above $100 on a major spot venue at any time on "
            "2026-12-31 UTC; otherwise NO."
        ),
        "closes_at": "2026-12-31T23:59:59Z",
    },
)

# Five-deposit simulated demo fixture: YES 1.50 ZEC / NO 0.60 ZEC on zec-above-100-2026.
DEMO_FIXTURE_BETS: tuple[dict[str, str | int], ...] = (
    {"side": "YES", "amount_zats": 50_000_000, "payout_label": "A"},
    {"side": "YES", "amount_zats": 75_000_000, "payout_label": "B"},
    {"side": "YES", "amount_zats": 25_000_000, "payout_label": "A"},
    {"side": "NO", "amount_zats": 40_000_000, "payout_label": "C"},
    {"side": "NO", "amount_zats": 20_000_000, "payout_label": "D"},
)
