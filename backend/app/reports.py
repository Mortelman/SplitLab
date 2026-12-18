from datetime import timedelta

from psycopg.types.json import Jsonb

from .db import connect
from .metrics import compare, imbalance

DELIVERY = timedelta(minutes=35)
WINDOW = timedelta(minutes=30)


def counts(db, eid):
    rows = db.execute(
        """
        SELECT variant, count(*) AS n, count(*) FILTER (WHERE EXISTS (
            SELECT 1 FROM events c
            WHERE c.experiment_id=a.experiment_id AND c.visitor_id=a.visitor_id
            AND c.kind='click' AND c.occurred_at BETWEEN joined_at AND joined_at + interval '30 minutes'
            AND c.received_at <= joined_at + interval '35 minutes'
        )) AS clicks
        FROM assignments a WHERE experiment_id=%s AND joined_at IS NOT NULL GROUP BY variant
    """,
        (eid,),
    ).fetchall()
    groups = {row["variant"]: row for row in rows}
    return [groups.get(v, {"variant": v, "n": 0, "clicks": 0}) for v in "AB"]


def complete(exp, groups, at):
    return at >= exp["started_at"] + timedelta(days=exp["days"]) and all(
        g["n"] >= exp["target"] for g in groups
    )


def summarize(db, exp, final=False):
    if exp["final"]:
        return exp["final"]
    groups = counts(db, exp["id"])
    issues = db.execute(
        "SELECT issue FROM diagnostics WHERE experiment_id=%s", (exp["id"],)
    ).fetchall()
    status = "waiting" if exp["stopped_at"] else "running"
    if final:
        status = "completed" if complete(exp, groups, exp["stopped_at"]) else "early"
    return {
        "groups": groups,
        "comparison": compare(groups),
        "status": status,
        "imbalance": imbalance(*(g["n"] for g in groups)) if final else None,
        "issues": [row["issue"] for row in issues],
    }


def tick():
    with connect() as db:
        rows = db.execute("""SELECT *,now() AS ts FROM experiments WHERE started_at IS NOT NULL AND final IS NULL
            AND (stopped_at <= now()-interval '35 minutes' OR
                 (stopped_at IS NULL AND started_at + days * interval '1 day' <= now()))
            FOR UPDATE SKIP LOCKED""").fetchall()
        for row in rows:
            if row["stopped_at"]:
                db.execute(
                    "UPDATE experiments SET final=%s WHERE id=%s",
                    (Jsonb(summarize(db, row, True)), row["id"]),
                )
            elif complete(row, counts(db, row["id"]), row["ts"]):
                db.execute(
                    "UPDATE experiments SET stopped_at=now(), reason='plan' WHERE id=%s",
                    (row["id"],),
                )
