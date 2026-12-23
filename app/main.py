from __future__ import annotations

import sqlite3
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager
from datetime import date
from pathlib import Path
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException, Query, Request, status
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.db import STATIC_DIR, get_connection, get_db_path, init_schema
from app.fifo import InsufficientStockError
from app.schemas import (
    DashboardResponse,
    MetaResponse,
    ReceiptCreate,
    ReceiptCreatedResponse,
    ResetResponse,
    SaleCreate,
    SaleCreatedResponse,
)
from app.seed import seed_if_empty
from app.services import (
    EntityNotFoundError,
    create_receipt,
    create_sale,
    get_dashboard,
    get_meta,
    reset_database,
)


def _bootstrap_db(db_path: Path) -> None:
    conn = get_connection(db_path)
    try:
        init_schema(conn)
        seed_if_empty(conn)
    finally:
        conn.close()


def _ensure_bootstrapped(app_instance: FastAPI) -> None:
    if not app_instance.state.bootstrapped:
        _bootstrap_db(app_instance.state.db_path)
        app_instance.state.bootstrapped = True


def get_db(request: Request) -> Iterator[sqlite3.Connection]:
    _ensure_bootstrapped(request.app)
    conn = get_connection(request.app.state.db_path)
    try:
        yield conn
    finally:
        conn.close()


DbConn = Annotated[sqlite3.Connection, Depends(get_db)]


def create_app(db_path: Path | None = None) -> FastAPI:
    resolved_db_path = db_path or get_db_path()

    @asynccontextmanager
    async def lifespan(app_instance: FastAPI) -> AsyncIterator[None]:
        _ensure_bootstrapped(app_instance)
        yield

    fastapi_app = FastAPI(
        title="EXPIM - Управленческая аналитика",
        description="Прототип системы учета поступлений, продаж, себестоимости FIFO и прибыли.",
        version="0.1.0",
        lifespan=lifespan,
    )
    fastapi_app.state.db_path = resolved_db_path
    fastapi_app.state.bootstrapped = False

    if STATIC_DIR.exists():
        fastapi_app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

    @fastapi_app.get("/", include_in_schema=False)
    def serve_index() -> FileResponse:
        return FileResponse(STATIC_DIR / "index.html")

    @fastapi_app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @fastapi_app.get("/api/meta", response_model=MetaResponse)
    def api_meta(conn: DbConn) -> MetaResponse:
        return get_meta(conn)

    @fastapi_app.get("/api/dashboard", response_model=DashboardResponse)
    def api_dashboard(
        conn: DbConn,
        date_from: Annotated[date | None, Query()] = None,
        date_to: Annotated[date | None, Query()] = None,
    ) -> DashboardResponse:
        if date_from is not None and date_to is not None and date_from > date_to:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Дата начала периода не может быть позже даты окончания.",
            )
        return get_dashboard(conn, date_from=date_from, date_to=date_to)

    @fastapi_app.post(
        "/api/receipts",
        response_model=ReceiptCreatedResponse,
        status_code=status.HTTP_201_CREATED,
    )
    def api_create_receipt(
        payload: ReceiptCreate,
        conn: DbConn,
    ) -> ReceiptCreatedResponse:
        try:
            return create_receipt(conn, payload)
        except (EntityNotFoundError, InsufficientStockError) as exc:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=str(exc),
            ) from exc

    @fastapi_app.post(
        "/api/sales",
        response_model=SaleCreatedResponse,
        status_code=status.HTTP_201_CREATED,
    )
    def api_create_sale(
        payload: SaleCreate,
        conn: DbConn,
    ) -> SaleCreatedResponse:
        try:
            return create_sale(conn, payload)
        except (EntityNotFoundError, InsufficientStockError) as exc:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=str(exc),
            ) from exc

    @fastapi_app.post("/api/reset", response_model=ResetResponse)
    def api_reset(conn: DbConn) -> ResetResponse:
        return reset_database(conn)

    return fastapi_app


app = create_app()
