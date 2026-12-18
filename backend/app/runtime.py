import secrets
from datetime import timedelta
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException, Request
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

from .db import connect, digest, experiment, project
from .reports import DELIVERY, WINDOW

router = APIRouter(prefix="/sdk")


class Page(BaseModel):
    model_config = ConfigDict(extra="forbid")
    project: str = Field(max_length=64)
    path: str = Field(max_length=512)


class Diagnosis(Page):
    issue: Literal["connected", "missing", "ambiguous"]
    experiment_id: UUID | None = None


class Visit(Page):
    visitor_id: UUID


class Event(BaseModel):
    model_config = ConfigDict(extra="forbid")
    event_id: UUID
    experiment_id: UUID
    visitor_id: UUID
    variant: Literal["A", "B"]
    type: Literal["join", "click"]
    occurred_at: AwareDatetime


def site(db, pid, request):
    p = project(db, pid, request.state.origin)
    if p["origin"] != getattr(request.state, "source", request.state.origin):
        raise HTTPException(403, "Другой сайт")
    return p


def check_page(db, body, request):
    if site(db, body.project, request)["path"] != body.path:
        raise HTTPException(403, "Другая страница")


@router.post("/diagnostics")
def diagnose(body: Diagnosis, request: Request):
    with connect() as db:
        check_page(db, body, request)
        if body.issue == "connected":
            db.execute(
                "UPDATE projects SET connected_at=now() WHERE id=%s AND origin=%s AND path=%s AND NOT archived",
                (
                    body.project,
                    getattr(request.state, "source", request.state.origin),
                    body.path,
                ),
            )
        elif body.experiment_id:
            exp = experiment(db, body.experiment_id)
            if exp["project"] != body.project or exp["final"]:
                raise HTTPException(409, "Эксперимент недоступен")
            db.execute(
                "INSERT INTO diagnostics VALUES (%s,%s) ON CONFLICT DO NOTHING",
                (body.experiment_id, body.issue),
            )
    return {"ok": True}


@router.post("/config")
def config(body: Visit, request: Request):
    with connect() as db:
        check_page(db, body, request)
        if db.execute(
            "SELECT 1 FROM sessions WHERE digest=%s AND expires_at>now()",
            (digest(request.cookies.get("sl_session", "")),),
        ).fetchone():
            return None
        # Keep a returning visitor's open conversion window ahead of the next test.
        exp = db.execute(
            """SELECT e.* FROM experiments e LEFT JOIN assignments a
          ON e.id=a.experiment_id AND a.visitor_id=%s
          WHERE e.project=%s AND e.started_at IS NOT NULL AND e.final IS NULL
          AND (e.stopped_at IS NULL OR a.joined_at >= now()-interval '30 minutes')
          ORDER BY e.stopped_at NULLS LAST LIMIT 1 FOR SHARE OF e""",
            (body.visitor_id, body.project),
        ).fetchone()
        if not exp:
            return None
        pair = (exp["id"], body.visitor_id)
        db.execute(
            """INSERT INTO assignments(experiment_id,visitor_id,variant)
            VALUES (%s,%s,%s) ON CONFLICT DO NOTHING""",
            (*pair, secrets.choice("AB")),
        )
        assignment = db.execute(
            "SELECT variant,joined_at FROM assignments WHERE experiment_id=%s AND visitor_id=%s",
            pair,
        ).fetchone()
        return dict(
            experiment_id=exp["id"],
            selector=exp["selector"],
            change=exp["change"],
            **assignment,
        )


@router.post("/events")
def event(body: Event, request: Request):
    with connect() as db:
        exp = experiment(db, body.experiment_id)
        site(db, exp["project"], request)
        pair = (body.experiment_id, body.visitor_id)
        row = db.execute(
            """SELECT *,clock_timestamp() AS ts FROM assignments
             WHERE experiment_id=%s AND visitor_id=%s FOR UPDATE""",
            pair,
        ).fetchone()
        if not row or body.variant != row["variant"]:
            raise HTTPException(422, "Неизвестное назначение")
        now = row["ts"]
        t = body.occurred_at
        if exp["final"] or (exp["stopped_at"] and now > exp["stopped_at"] + DELIVERY):
            raise HTTPException(409, "Отчёт зафиксирован")
        if (
            t < row["assigned_at"]
            or t > now + timedelta(seconds=5)
            or now > t + DELIVERY
        ):
            raise HTTPException(422, "Недопустимое время")
        if body.type == "join" and exp["stopped_at"] and t > exp["stopped_at"]:
            raise HTTPException(409, "Набор закрыт")
        if (
            body.type == "click"
            and row["joined_at"]
            and (
                t < row["joined_at"]
                or t > row["joined_at"] + WINDOW
                or now > row["joined_at"] + DELIVERY
            )
        ):
            raise HTTPException(422, "Вне окна конверсии")
        saved = db.execute(
            """INSERT INTO events VALUES (%s,%s,%s,%s,%s,%s)
          ON CONFLICT DO NOTHING RETURNING event_id""",
            (body.event_id, *pair, body.type, t, now),
        ).fetchone()
        if saved and body.type == "join":
            db.execute(
                """UPDATE assignments SET joined_at=least(joined_at,%s)
                WHERE experiment_id=%s AND visitor_id=%s""",
                (t, *pair),
            )
    return {"ok": True}
