"""FastAPI application for zpoly (setting up the 8-route API surface)."""

from __future__ import annotations

import asyncio
import hmac
import logging
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, suppress
from datetime import datetime, timezone
from pathlib import Path
from typing import Annotated, Any

import aiosqlite
from dotenv import load_dotenv
from fastapi import Depends, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.config import Settings
from app.db import check_mode_consistency, connect, init_db
from app.models import (
    AppError,
    CreateMarketRequest,
    IngestRequest,
    ResolveRequest,
    SimulateBetRequest,
)
from app.services.ingest import ingest_request, ingest_simulated_bet
from app.services.markets import (
    create_market,
    get_market_detail,
    list_markets,
    seed_demo_markets,
)
from app.services.pool import utc_now_iso
from app.services.resolve import (
    get_admin_payout_queue,
    get_public_payout_summary,
    resolve_market,
)
from app.services.wallet_worker import wallet_worker_loop
from app.zcash_client import MemoError, MockZcashClient, build_zcash_client
from app.zcash_wallet import DevtoolWallet

load_dotenv()

logger = logging.getLogger("zpoly")

STATIC_DIR = Path(__file__).resolve().parents[1] / "static"
INDEX_HTML = STATIC_DIR / "index.html"

_FALLBACK_HTML = """<!doctype html>
<html lang="en">
<head><meta charset="utf-8"><title>zpoly</title></head>
<body>
<h1>zpoly API</h1>
<p>The JSON API is running. The UI asset static/index.html was not found.</p>
</body>
</html>
"""


def _server_now() -> datetime:
    return datetime.now(timezone.utc)


async def get_db(request: Request) -> AsyncIterator[aiosqlite.Connection]:
    """Per-request aiosqlite connection."""

    settings: Settings = request.app.state.settings
    conn = await connect(settings.database_path)
    try:
        yield conn
    finally:
        await conn.close()


def get_settings(request: Request) -> Settings:
    return request.app.state.settings


def _header_token(request: Request, primary: str, alias: str) -> str | None:
    return request.headers.get(primary) or request.headers.get(alias)


def require_admin(
    request: Request,
    settings: Annotated[Settings, Depends(get_settings)],
) -> None:
    token = _header_token(request, "X-Admin-Token", "ADMIN_TOKEN")
    if not token or not hmac.compare_digest(token, settings.admin_token):
        raise AppError(401, "UNAUTHORIZED", "Invalid or missing admin token")


def require_ingest(
    request: Request,
    settings: Annotated[Settings, Depends(get_settings)],
) -> None:
    token = _header_token(request, "X-Ingest-Token", "INGEST_TOKEN")
    if not token or not hmac.compare_digest(token, settings.ingest_token):
        raise AppError(401, "UNAUTHORIZED", "Invalid or missing ingest token")


DbConn = Annotated[aiosqlite.Connection, Depends(get_db)]
SettingsDep = Annotated[Settings, Depends(get_settings)]
AdminGuard = Annotated[None, Depends(require_admin)]
IngestGuard = Annotated[None, Depends(require_ingest)]


def create_app(settings: Settings | None = None) -> FastAPI:
    """Build the FastAPI app. Tests can pass an explicit Settings instance."""

    resolved_settings = settings or Settings.from_env()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        await init_db(resolved_settings.database_path)
        conn = await connect(resolved_settings.database_path)
        try:
            await check_mode_consistency(conn, resolved_settings.zec_mode)
            client = app.state.zcash_client
            if resolved_settings.seed_demo_markets and resolved_settings.zec_mode == "simulated":
                await seed_demo_markets(conn, resolved_settings.zec_mode, client)
            elif resolved_settings.seed_demo_markets:
                logger.warning(
                    "Demo seeding skipped in real mode; create markets explicitly with shielded_address"
                )
        finally:
            await conn.close()

        wallet = app.state.wallet
        worker_task: asyncio.Task[None] | None = None
        wakeup = asyncio.Event() if wallet is not None else None
        app.state.wallet_wakeup = wakeup
        if wallet is not None:
            worker_task = asyncio.create_task(
                wallet_worker_loop(
                    resolved_settings.database_path,
                    resolved_settings,
                    app.state.zcash_client,
                    wallet,
                    wakeup,
                )
            )
        try:
            yield
        finally:
            if worker_task is not None:
                worker_task.cancel()
                with suppress(asyncio.CancelledError):
                    await worker_task

    app = FastAPI(
        title="zpoly",
        version="2.0.0",
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
        lifespan=lifespan,
    )
    app.state.settings = resolved_settings
    wallet: DevtoolWallet | None = None
    if resolved_settings.zec_mode == "real" and resolved_settings.zcash_wallet_cli:
        wallet = DevtoolWallet(
            cli_path=resolved_settings.zcash_wallet_cli,
            wallet_dir=resolved_settings.zcash_wallet_dir,
            identity_path=resolved_settings.zcash_wallet_identity,
            server=resolved_settings.zcash_wallet_server,
            min_confirmations=resolved_settings.min_confirmations,
        )
    app.state.wallet = wallet
    app.state.wallet_wakeup = None
    app.state.zcash_client = build_zcash_client(
        resolved_settings.zec_mode,
        resolved_settings.zec_network,
        lightwalletd_url=resolved_settings.lightwalletd_url,
        market_shielded_addr=resolved_settings.market_shielded_addr,
        wallet=wallet,
    )

    # ------------------------------------------------------------------
    # Error handlers: safe error shapes, never echo request input
    # ------------------------------------------------------------------

    @app.exception_handler(AppError)
    async def handle_app_error(request: Request, exc: AppError) -> JSONResponse:
        return JSONResponse(status_code=exc.status_code, content=exc.to_dict())

    @app.exception_handler(MemoError)
    async def handle_memo_error(request: Request, exc: MemoError) -> JSONResponse:
        return JSONResponse(
            status_code=422,
            content={"error": {"code": exc.code, "message": exc.message}},
        )

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
        return JSONResponse(
            status_code=422,
            content={"error": {"code": "INVALID_REQUEST", "message": "Invalid request payload"}},
        )

    @app.exception_handler(StarletteHTTPException)
    async def handle_http_exception(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        if exc.status_code == 404:
            code, message = "NOT_FOUND", "Not found"
        elif exc.status_code == 405:
            code, message = "METHOD_NOT_ALLOWED", "Method not allowed"
        else:
            code, message = "HTTP_ERROR", "Request failed"
        return JSONResponse(status_code=exc.status_code, content={"error": {"code": code, "message": message}})

    @app.exception_handler(Exception)
    async def handle_unexpected_error(request: Request, exc: Exception) -> JSONResponse:
        logger.error(
            "Unhandled error on %s %s: %s", request.method, request.url.path, type(exc).__name__
        )
        return JSONResponse(
            status_code=500,
            content={"error": {"code": "INTERNAL_ERROR", "message": "Internal server error"}},
        )

    # ------------------------------------------------------------------
    # Request logging/security headers (method, path template, status, duration only)
    # ------------------------------------------------------------------

    @app.middleware("http")
    async def request_logging(request: Request, call_next: Any) -> Any:
        start = time.perf_counter()
        response = await call_next(request)
        duration_ms = (time.perf_counter() - start) * 1000.0
        if request.url.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        logger.info("%s %s -> %s %.1fms", request.method, request.url.path, response.status_code, duration_ms)
        return response

    # ------------------------------------------------------------------
    # Static single-page UI (local qr.js/app.js; Tailwind CDN is the only external asset)
    # ------------------------------------------------------------------

    if STATIC_DIR.is_dir():
        app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

    def _index_response() -> Any:
        if INDEX_HTML.is_file():
            return FileResponse(
                str(INDEX_HTML),
                media_type="text/html",
                headers={"Cache-Control": "no-cache"},
            )
        return HTMLResponse(content=_FALLBACK_HTML, headers={"Cache-Control": "no-cache"})

    @app.get("/", response_class=HTMLResponse, include_in_schema=False)
    async def public_shell() -> Any:
        return _index_response()

    @app.get("/admin", response_class=HTMLResponse, include_in_schema=False)
    async def admin_shell() -> Any:
        return _index_response()

    # ------------------------------------------------------------------
    # Public read routes
    # ------------------------------------------------------------------

    @app.get("/api/markets")
    async def api_list_markets(conn: DbConn, settings: SettingsDep) -> dict[str, Any]:
        now = _server_now()
        markets = await list_markets(conn, settings.zec_mode, now=now)
        return {
            "mode": settings.zec_mode,
            "simulator_enabled": settings.simulator_enabled,
            "server_time": utc_now_iso(now),
            "markets": markets,
        }

    @app.get("/api/markets/{market_id}")
    async def api_get_market(market_id: str, conn: DbConn, settings: SettingsDep) -> dict[str, Any]:
        now = _server_now()
        detail = await get_market_detail(
            conn, market_id, now=now, recent_limit=settings.recent_bets_limit
        )
        return {
            "mode": settings.zec_mode,
            "simulator_enabled": settings.simulator_enabled,
            "server_time": utc_now_iso(now),
            "market": detail["market"],
            "recent_bets": detail["recent_bets"],
        }

    @app.get("/api/markets/{market_id}/payouts/summary")
    async def api_public_payout_summary(market_id: str, conn: DbConn) -> dict[str, Any]:
        return await get_public_payout_summary(conn, market_id)

    # ------------------------------------------------------------------
    # Admin routes
    # ------------------------------------------------------------------

    @app.post("/api/markets", status_code=201)
    async def api_create_market(
        body: CreateMarketRequest,
        request: Request,
        conn: DbConn,
        settings: SettingsDep,
        _admin: AdminGuard,
    ) -> JSONResponse:
        now = _server_now()
        client = request.app.state.zcash_client
        market = await create_market(conn, body, settings.zec_mode, client, now=now)
        return JSONResponse(status_code=201, content={"market": market})

    @app.post("/api/markets/{market_id}/resolve")
    async def api_resolve_market(
        market_id: str,
        body: ResolveRequest,
        request: Request,
        conn: DbConn,
        settings: SettingsDep,
        _admin: AdminGuard,
    ) -> dict[str, Any]:
        now = _server_now()
        result = await resolve_market(conn, market_id, body.outcome, settings.zec_mode, now=now)
        wakeup = getattr(request.app.state, "wallet_wakeup", None)
        if wakeup is not None:
            wakeup.set()
        return result

    @app.get("/api/admin/markets/{market_id}/payouts")
    async def api_admin_payout_queue(
        market_id: str,
        request: Request,
        conn: DbConn,
        settings: SettingsDep,
        _admin: AdminGuard,
    ) -> dict[str, Any]:
        client = request.app.state.zcash_client
        backend_status = (
            "ok" if settings.zec_mode == "simulated" else getattr(client, "backend_status", "unavailable")
        )
        return await get_admin_payout_queue(conn, market_id, backend_status=backend_status)

    # ------------------------------------------------------------------
    # Ingest and simulator routes
    # ------------------------------------------------------------------

    @app.post("/api/zcash/ingest")
    async def api_ingest(
        body: IngestRequest,
        request: Request,
        conn: DbConn,
        settings: SettingsDep,
        _ingest: IngestGuard,
    ) -> JSONResponse:
        now = _server_now()
        client = request.app.state.zcash_client
        result = await ingest_request(
            conn,
            body,
            client,
            mode=settings.zec_mode,
            min_confirmations=settings.min_confirmations,
            now=now,
        )
        if result.pending:
            return JSONResponse(
                status_code=202,
                content={"accepted": False, "duplicate": False, "pending": True, "market": None},
            )
        return JSONResponse(
            status_code=200,
            content={
                "accepted": True,
                "duplicate": result.duplicate,
                "pending": False,
                "market": result.market,
            },
        )

    @app.post("/api/dev/simulate-bet")
    async def api_simulate_bet(
        body: SimulateBetRequest,
        request: Request,
        conn: DbConn,
        settings: SettingsDep,
    ) -> dict[str, Any]:
        if not settings.simulator_enabled:
            raise AppError(404, "SIMULATOR_UNAVAILABLE", "Simulator is not available")
        client = request.app.state.zcash_client
        if not isinstance(client, MockZcashClient):
            raise AppError(404, "SIMULATOR_UNAVAILABLE", "Simulator is not available")
        now = _server_now()
        result = await ingest_simulated_bet(
            conn,
            body,
            client,
            min_confirmations=settings.min_confirmations,
            now=now,
        )
        return {"accepted": True, "market": result.market}

    return app


app = create_app()
