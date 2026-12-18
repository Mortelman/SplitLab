from typing import Literal
from urllib.parse import urlsplit
from uuid import uuid4

import psycopg
from fastapi import APIRouter, HTTPException, Request
from pydantic import (
    AnyHttpUrl,
    BaseModel,
    ConfigDict,
    Field,
    TypeAdapter,
    ValidationError,
)

from .db import ORIGINS, author, connect

router = APIRouter(prefix="/api/projects")
http_url = TypeAdapter(AnyHttpUrl)


class ProjectInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    name: str = Field(min_length=1, max_length=80)
    template: Literal["custom", "coffee", "shop"] = "custom"
    url: str | None = Field(default=None, max_length=2048)


class ProjectEdit(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    name: str | None = Field(default=None, min_length=1, max_length=80)
    url: str | None = Field(default=None, max_length=2048)
    archived: bool | None = None


def normalize(value):
    try:
        url = http_url.validate_python(value)
    except ValidationError:
        raise HTTPException(422, "Укажите полный адрес сайта с https://") from None
    local = url.host in ("localhost", "127.0.0.1", "[::1]")
    if url.username or url.password or (url.scheme != "https" and not local):
        raise HTTPException(
            422, "Нужен HTTPS-адрес без логина и пароля. HTTP доступен только локально."
        )
    parts = urlsplit(str(url))
    origin = f"{parts.scheme}://{parts.netloc}"
    if origin in ORIGINS:
        raise HTTPException(422, "Для страниц самого SplitLab выберите готовый пример.")
    if len(parts.path) > 512:
        raise HTTPException(422, "Путь страницы длиннее 512 символов")
    return origin, parts.path or "/"


def save(db, sql, params):
    try:
        return db.execute(sql, params).fetchone()
    except psycopg.errors.UniqueViolation:
        raise HTTPException(
            409, "Этот адрес уже есть в ваших проектах. Проверьте также архив."
        ) from None


@router.get("")
def projects(request: Request):
    with connect() as db:
        owner = author(db, request)
        rows = db.execute(
            """SELECT * FROM projects WHERE owner=%s AND app_origin=%s
                     ORDER BY created_at,id""",
            (owner, request.state.origin),
        ).fetchall()
        history = db.execute(
            """SELECT e.id,e.project,e.change,e.started_at,e.stopped_at,e.selector,
              e.final IS NOT NULL AS finalized FROM experiments e JOIN projects p ON p.id=e.project
              WHERE e.owner=%s AND p.app_origin=%s AND e.started_at IS NOT NULL ORDER BY e.started_at DESC""",
            (owner, request.state.origin),
        ).fetchall()
        by_id = {row["id"]: row for row in rows}
        for row in rows:
            row["experiments"] = []
        for entry in history:
            by_id[entry["project"]]["experiments"].append(entry)
        return rows


@router.post("", status_code=201)
def add_project(body: ProjectInput, request: Request):
    with connect() as db:
        owner = author(db, request)
        pid = uuid4().hex
        app_origin = request.state.origin
        if body.template == "custom":
            origin, path = normalize(body.url)
        else:
            origin, path = app_origin, f"/examples/{body.template}/{pid}/"
        return save(
            db,
            """INSERT INTO projects(id,owner,name,origin,path,template,app_origin)
            VALUES (%s,%s,%s,%s,%s,%s,%s) RETURNING *""",
            (pid, owner, body.name, origin, path, body.template, app_origin),
        )


@router.patch("/{pid}")
def edit_project(pid: str, body: ProjectEdit, request: Request):
    with connect() as db:
        owner = author(db, request)
        db.execute("SELECT login FROM authors WHERE login=%s FOR UPDATE", (owner,))
        p = db.execute(
            "SELECT * FROM projects WHERE id=%s AND owner=%s AND app_origin=%s FOR UPDATE",
            (pid, owner, request.state.origin),
        ).fetchone()
        if not p:
            raise HTTPException(403, "Нет доступа к проекту")
        address = p["origin"], p["path"]
        if body.url is not None:
            if p["template"] != "custom":
                raise HTTPException(422, "У встроенного примера фиксированный адрес")
            address = normalize(body.url)
        changed = address != (p["origin"], p["path"])
        if (changed or body.archived) and db.execute(
            "SELECT 1 FROM experiments WHERE project=%s AND started_at IS NOT NULL AND final IS NULL",
            (pid,),
        ).fetchone():
            raise HTTPException(
                409, "Дождитесь фиксации отчёта после остановки набора."
            )
        return save(
            db,
            """UPDATE projects SET name=coalesce(%s,name), archived=coalesce(%s,archived),
            origin=%s,path=%s,connected_at=CASE WHEN %s THEN NULL ELSE connected_at END WHERE id=%s RETURNING *""",
            (body.name, body.archived, *address, changed, pid),
        )
