"""Environment-driven application settings with fail-closed validation."""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Literal

DEV_ADMIN_TOKEN = "dev-admin-token-change-me"
DEV_INGEST_TOKEN = "dev-ingest-token-change-me"
DEV_TOKENS = frozenset({DEV_ADMIN_TOKEN, DEV_INGEST_TOKEN})


def _parse_bool(raw: str, name: str) -> bool:
    value = raw.strip().lower()
    if value in {"1", "true", "yes", "on"}:
        return True
    if value in {"0", "false", "no", "off"}:
        return False
    raise ValueError(f"{name} must be a boolean (true/false)")


def _parse_int(raw: str, name: str, *, minimum: int) -> int:
    try:
        value = int(raw.strip())
    except (TypeError, ValueError):
        raise ValueError(f"{name} must be an integer") from None
    if value < minimum:
        raise ValueError(f"{name} must be >= {minimum}")
    return value


@dataclass(frozen=True)
class Settings:
    zec_mode: Literal["simulated", "real"] = "simulated"
    zec_network: str = "testnet"
    database_path: str = "data/zpoly.db"
    admin_token: str = DEV_ADMIN_TOKEN
    ingest_token: str = DEV_INGEST_TOKEN
    enable_simulator: bool = True
    seed_demo_markets: bool = True
    min_confirmations: int = 1
    lightwalletd_url: str = ""
    recent_bets_limit: int = 10
    market_shielded_addr: str | None = None

    def __post_init__(self) -> None:
        if self.zec_mode not in ("simulated", "real"):
            raise ValueError("ZEC_MODE must be 'simulated' or 'real'")
        if self.zec_network != "testnet":
            raise ValueError("ZEC_NETWORK must be 'testnet'; mainnet is refused by this MVP")
        if not isinstance(self.database_path, str) or not self.database_path.strip():
            raise ValueError("DATABASE_PATH must be a non-empty path")
        if not isinstance(self.admin_token, str) or not self.admin_token.strip():
            raise ValueError("ADMIN_TOKEN must be a non-empty string")
        if not isinstance(self.ingest_token, str) or not self.ingest_token.strip():
            raise ValueError("INGEST_TOKEN must be a non-empty string")
        if self.admin_token == self.ingest_token:
            raise ValueError("ADMIN_TOKEN and INGEST_TOKEN must be different")
        if self.zec_mode == "real":
            if self.admin_token in DEV_TOKENS:
                raise ValueError("Real mode requires a non-default ADMIN_TOKEN")
            if self.ingest_token in DEV_TOKENS:
                raise ValueError("Real mode requires a non-default INGEST_TOKEN")
        if isinstance(self.min_confirmations, bool) or not isinstance(self.min_confirmations, int) or self.min_confirmations < 1:
            raise ValueError("MIN_CONFIRMATIONS must be an integer >= 1")
        if isinstance(self.recent_bets_limit, bool) or not isinstance(self.recent_bets_limit, int) or self.recent_bets_limit < 1:
            raise ValueError("RECENT_BETS_LIMIT must be an integer >= 1")
        if self.market_shielded_addr is not None:
            if not isinstance(self.market_shielded_addr, str) or not self.market_shielded_addr.strip():
                raise ValueError("MARKET_SHIELDED_ADDR must be a non-empty string or unset")

    @property
    def enable_simulator_effective(self) -> bool:
        """Simulator is available only in simulated mode with the flag enabled."""

        return self.zec_mode == "simulated" and self.enable_simulator

    @property
    def simulator_enabled(self) -> bool:
        """Public metadata name for the effective simulator flag."""

        return self.enable_simulator_effective

    @classmethod
    def from_env(cls) -> "Settings":
        """Build settings from environment variables (after load_dotenv)."""

        mode = os.getenv("ZEC_MODE", "simulated").strip().lower()
        market_shielded_addr = os.getenv("MARKET_SHIELDED_ADDR", "").strip() or None
        return cls(
            zec_mode=mode,  # type: ignore[arg-type]
            zec_network=os.getenv("ZEC_NETWORK", "testnet").strip().lower(),
            database_path=os.getenv("DATABASE_PATH", "data/zpoly.db").strip(),
            admin_token=os.getenv("ADMIN_TOKEN", DEV_ADMIN_TOKEN).strip(),
            ingest_token=os.getenv("INGEST_TOKEN", DEV_INGEST_TOKEN).strip(),
            enable_simulator=_parse_bool(os.getenv("ENABLE_SIMULATOR", "true"), "ENABLE_SIMULATOR"),
            seed_demo_markets=_parse_bool(os.getenv("SEED_DEMO_MARKETS", "true"), "SEED_DEMO_MARKETS"),
            min_confirmations=_parse_int(os.getenv("MIN_CONFIRMATIONS", "1"), "MIN_CONFIRMATIONS", minimum=1),
            lightwalletd_url=os.getenv("LIGHTWALLETD_URL", "").strip(),
            recent_bets_limit=_parse_int(os.getenv("RECENT_BETS_LIMIT", "10"), "RECENT_BETS_LIMIT", minimum=1),
            market_shielded_addr=market_shielded_addr,
        )
