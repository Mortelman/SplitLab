import hashlib
import os
import secrets
from pathlib import Path

import psycopg
from fastapi import HTTPException, Request
from psycopg.rows import dict_row

ORIGINS = ("http://localhost:8765", "https://localhost:8443")


def connect():
    return psycopg.connect(row_factory=dict_row)


def password_hash(password, salt):
    return (
        salt
        + ":"
        + hashlib.scrypt(password.encode(), salt=salt.encode(), n=16384, r=8, p=1).hex()
    )


def initialize():
    with connect() as db:
        for migration in sorted(
            (Path(__file__).parents[1] / "migrations").glob("*.sql")
        ):
            db.execute(migration.read_text())
        for login, key in [("demo", "AUTHOR_PASSWORD"), ("second", "SECOND_PASSWORD")]:
            db.execute(
                "INSERT INTO authors VALUES (%s,%s) ON CONFLICT DO NOTHING",
                (login, password_hash(os.environ[key], secrets.token_hex(16))),
            )
            for i, origin in enumerate(ORIGINS):
                db.execute(
                    """INSERT INTO projects(id,owner,origin,app_origin,path)
                    VALUES (%s,%s,%s,%s,%s) ON CONFLICT (id) DO NOTHING""",
                    (
                        f"{login}-{i}",
                        login,
                        origin,
                        origin,
                        "/landing/" if login == "demo" else "/control/",
                    ),
                )


def digest(token):
    return hashlib.sha256(token.encode()).hexdigest()


def author(db, request: Request):
    session = db.execute(
        "SELECT author FROM sessions WHERE digest=%s AND expires_at>now()",
        (digest(request.cookies.get("sl_session", "")),),
    ).fetchone()
    if not session:
        raise HTTPException(401, "Войдите в SplitLab")
    return session["author"]


def project(db, pid, origin):
    row = db.execute(
        "SELECT * FROM projects WHERE id=%s AND app_origin=%s", (pid, origin)
    ).fetchone()
    if not row or row["archived"]:
        raise HTTPException(403, "Страница не подключена")
    return row


def experiment(db, eid, owner=None, lock=False):
    row = db.execute(
        "SELECT * FROM experiments WHERE id=%s"
        + (" FOR UPDATE" if lock else " FOR SHARE"),
        (eid,),
    ).fetchone()
    if not row or (owner and row["owner"] != owner):
        raise HTTPException(403, "Нет доступа к эксперименту")
    return row
