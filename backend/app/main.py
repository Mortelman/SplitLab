import asyncio
import logging
import secrets
from contextlib import asynccontextmanager, suppress
from uuid import UUID, uuid4

import psycopg
from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, Field, model_validator

from .db import (
    ORIGINS,
    author,
    connect,
    digest,
    experiment,
    initialize,
    password_hash,
    project,
)
from .metrics import sample_size
from .projects import router as projects_router
from .reports import summarize, tick
from .runtime import router


async def scheduler():
    while True:
        try:
            await asyncio.to_thread(tick)
        except psycopg.Error:
            logging.getLogger(__name__).error("Experiment scheduler database error")
        await asyncio.sleep(10)


@asynccontextmanager
async def lifespan(app):
    initialize()
    task = asyncio.create_task(scheduler())
    try:
        yield
    finally:
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task


app = FastAPI(title="SplitLab", lifespan=lifespan, docs_url=None, redoc_url=None)
app.include_router(router)
app.include_router(projects_router)


@app.middleware("http")
async def local_only(request: Request, call_next):
    if request.url.path != "/health":
        origin = next(
            (
                url
                for url in ORIGINS
                if url.split("//")[1] == request.headers.get("host")
            ),
            None,
        )
        source = request.headers.get("origin", origin)
        sdk = request.url.path.startswith("/sdk/")
        if not origin or (
            not sdk
            and source != origin
            and not source.startswith("chrome-extension://")
        ):
            return JSONResponse({"detail": "Недопустимый источник"}, 403)
        if (
            request.method in {"POST", "PATCH"}
            and request.headers.get("content-type", "").split(";")[0]
            != "application/json"
        ):
            return JSONResponse({"detail": "Ожидается JSON"}, 415)
        request.state.origin = origin
        request.state.source = source
        if sdk:
            response = (
                Response(status_code=204)
                if request.method == "OPTIONS"
                else await call_next(request)
            )
            # SDK only. The handler checks Origin against the registered project.
            response.headers["Access-Control-Allow-Origin"] = "*"
            response.headers["Access-Control-Allow-Methods"] = "POST"
            response.headers["Access-Control-Allow-Headers"] = "Content-Type"
            return response
    return await call_next(request)


@app.exception_handler(RequestValidationError)
async def invalid(request, exc):
    return JSONResponse({"detail": "Проверьте параметры запроса"}, 422)


class Login(BaseModel):
    login: str = Field(max_length=80)
    password: str = Field(max_length=128)


@app.get("/health")
def health():
    with connect() as db:
        db.execute("SELECT 1")
    return {"ok": True}


@app.post("/api/session")
def login(body: Login, request: Request, response: Response):
    with connect() as db:
        row = db.execute(
            "SELECT password_hash FROM authors WHERE login=%s", (body.login,)
        ).fetchone()
        hashed = row["password_hash"] if row else "unknown:"
        if not secrets.compare_digest(
            password_hash(body.password, hashed.split(":")[0]), hashed
        ):
            raise HTTPException(401, "Неверный логин или пароль")
        token = secrets.token_urlsafe(32)
        db.execute(
            "DELETE FROM sessions WHERE expires_at<=now() OR digest=%s",
            (digest(request.cookies.get("sl_session", "")),),
        )
        db.execute(
            "INSERT INTO sessions VALUES (%s,%s,now()+interval '12 hours')",
            (digest(token), body.login),
        )
        response.set_cookie(
            "sl_session",
            token,
            httponly=True,
            samesite="strict",
            secure=request.state.origin.startswith("https"),
            max_age=43200,
        )
    return {"login": body.login}


@app.delete("/api/session")
def logout(request: Request, response: Response):
    with connect() as db:
        db.execute(
            "DELETE FROM sessions WHERE digest=%s",
            (digest(request.cookies.get("sl_session", "")),),
        )
    response.delete_cookie("sl_session")
    return {"ok": True}


class Change(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: str | None = Field(default=None, min_length=1, max_length=100)
    color: str | None = Field(default=None, pattern=r"^#[a-fA-F0-9]{6}$")

    @model_validator(mode="after")
    def valid(self):
        if bool(self.text and self.text.strip()) == bool(self.color) or (
            self.text is not None and self.color
        ):
            raise ValueError("Choose one change")
        return self


class Draft(BaseModel):
    model_config = ConfigDict(extra="forbid")
    selector: str = Field(min_length=1, max_length=512)
    change: Change
    baseline: float = Field(gt=0, lt=1)
    delta: float = Field(gt=0, lt=1)
    days: int = Field(ge=1, le=30, strict=True)


@app.post("/api/projects/{pid}/experiments", status_code=201)
def create(pid: str, body: Draft, request: Request):
    with connect() as db:
        owner = author(db, request)
        page = project(db, pid, request.state.origin)
        if page["owner"] != owner:
            raise HTTPException(403, "Нет доступа")
        if (
            not body.selector.strip()
            or body.baseline + body.delta >= 1
            or body.delta < 1e-9
        ):
            raise HTTPException(422, "Проверьте селектор, конверсию и эффект")
        target = sample_size(body.baseline, body.delta)
        eid = uuid4()
        db.execute(
            """INSERT INTO experiments(id,project,owner,selector,change,baseline,delta,days,target,page_url)
             VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
            (
                eid,
                pid,
                owner,
                body.selector,
                Jsonb(body.change.model_dump(exclude_none=True)),
                body.baseline,
                body.delta,
                body.days,
                target,
                page["origin"] + page["path"],
            ),
        )
    return {"id": eid, "target": target}


@app.post("/api/experiments/{eid}/start")
def start(eid: UUID, request: Request):
    with connect() as db:
        owner = author(db, request)
        db.execute("SELECT login FROM authors WHERE login=%s FOR UPDATE", (owner,))
        exp = experiment(db, eid, owner, lock=True)
        if exp["started_at"]:
            raise HTTPException(409, "Эксперимент уже запускался")
        page = project(db, exp["project"], request.state.origin)
        if exp["page_url"] != page["origin"] + page["path"]:
            raise HTTPException(409, "Адрес изменился. Настройте тест заново.")
        if not page["connected_at"]:
            raise HTTPException(409, "Нет сигнала SDK с лендинга")
        active = db.execute(
            "SELECT id FROM experiments WHERE owner=%s AND started_at IS NOT NULL AND stopped_at IS NULL",
            (owner,),
        ).fetchone()
        if active:
            raise HTTPException(409, f"Уже идёт эксперимент {active['id']}")
        db.execute("UPDATE experiments SET started_at=now() WHERE id=%s", (eid,))
    return {"id": eid}


@app.post("/api/experiments/{eid}/stop")
def stop(eid: UUID, request: Request):
    with connect() as db:
        exp = experiment(db, eid, author(db, request), lock=True)
        if not exp["started_at"] or exp["stopped_at"]:
            raise HTTPException(409, "Набор не идёт")
        db.execute(
            "UPDATE experiments SET stopped_at=now(), reason='manual' WHERE id=%s",
            (eid,),
        )
    return {"id": eid}


@app.get("/api/experiments/{eid}/report")
def report(eid: UUID, request: Request):
    with connect() as db:
        exp = experiment(db, eid, author(db, request))
        if not exp["started_at"]:
            raise HTTPException(409, "Эксперимент ещё не запущен")
        data = summarize(db, exp)
        exp.pop("final")
        return {**exp, **data}
