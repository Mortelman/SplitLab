"""Run inside the API container with an isolated, disposable PostgreSQL schema."""

import os
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from uuid import uuid4

from app.db import ORIGINS, connect, digest, initialize
from app.main import Draft, create, report, start, stop
from app.metrics import compare, imbalance, sample_size
from app.projects import ProjectEdit, ProjectInput, add_project, edit_project, projects
from app.reports import tick
from app.runtime import Diagnosis, Event, Visit, config, diagnose, event
from fastapi import HTTPException
from psycopg import sql
from pydantic import ValidationError

PAGE = {"project": "demo-0", "path": "/landing/"}
DRAFT = {
    "selector": "#consult",
    "change": {"text": "B"},
    "baseline": 0.1,
    "delta": 0.02,
    "days": 7,
}


class Statistics(unittest.TestCase):
    def test_srs_examples(self):
        self.assertEqual(sample_size(0.1, 0.02), 3841)
        self.assertEqual(sample_size(0.2, 0.05), 1094)
        result = compare([{"n": 1000, "clicks": 100}, {"n": 1000, "clicks": 120}])
        self.assertEqual([round(x * 100, 2) for x in result.values()], [2, -0.75, 4.76])
        self.assertIsNone(compare([{"n": 0}, {"n": 4}]))
        self.assertTrue(imbalance(900, 1100))
        self.assertFalse(imbalance(1000, 1000))

    def test_invalid_changes(self):
        for change in (
            {"text": ""},
            {"text": "x" * 101},
            {"color": "#fff"},
            {"color": "#ff1111", "text": "B"},
            {},
        ):
            with self.assertRaises(ValidationError):
                Draft(**{**DRAFT, "change": change})


class Experiments(unittest.TestCase):
    def setUp(self):
        name = "test_" + uuid4().hex
        schema = sql.Identifier(name)
        with connect() as db:
            db.execute(sql.SQL("CREATE SCHEMA {}").format(schema))

        def cleanup():
            os.environ.pop("PGOPTIONS", None)
            with connect() as db:
                db.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(schema))

        self.addCleanup(cleanup)
        os.environ["PGOPTIONS"] = "-c search_path=" + name
        initialize()
        state = SimpleNamespace(origin=ORIGINS[0])
        self.guest = SimpleNamespace(state=state, cookies={})
        self.owner = SimpleNamespace(state=state, cookies={"sl_session": "test"})
        with connect() as db:
            db.execute(
                "INSERT INTO sessions VALUES (%s,'demo',now()+interval '1 hour')",
                (digest("test"),),
            )
        self.eid = self.draft()
        self.visit = Visit(**PAGE, visitor_id=uuid4())

    def draft(self):
        return create("demo-0", Draft(**DRAFT), self.owner)["id"]

    def launch(self):
        diagnose(Diagnosis(**PAGE, issue="connected"), self.guest)
        start(self.eid, self.owner)
        assignment = config(self.visit, self.guest)
        self.base = {
            "experiment_id": self.eid,
            "visitor_id": self.visit.visitor_id,
            "variant": assignment["variant"],
        }
        self.now = datetime.now(UTC)

    def send(self, kind, ts, key=None):
        event(
            Event(**self.base, event_id=key or uuid4(), type=kind, occurred_at=ts),
            self.guest,
        )

    def totals(self):
        groups = report(self.eid, self.owner)["groups"]
        return tuple(sum(g[k] for g in groups) for k in ("n", "clicks"))

    def test_parallel_start(self):
        with self.assertRaises(HTTPException):
            start(self.eid, self.owner)
        diagnose(Diagnosis(**PAGE, issue="connected"), self.guest)

        def attempt(eid):
            try:
                start(eid, self.owner)
                return 200
            except HTTPException as e:
                return e.status_code

        with ThreadPoolExecutor(2) as pool:
            self.assertEqual(
                sorted(pool.map(attempt, (self.eid, self.draft()))), [200, 409]
            )

    def test_duplicates_and_reverse_delivery(self):
        self.launch()
        self.assertEqual(self.totals(), (0, 0))
        self.assertIsNone(config(self.visit, self.owner))
        self.assertEqual(
            config(self.visit, self.guest)["variant"], self.base["variant"]
        )
        click, join = uuid4(), uuid4()
        self.send("click", self.now, click)
        self.assertEqual(self.totals(), (0, 0))
        for _ in range(10):
            self.send("join", self.now, join)
            self.send("click", self.now, click)
            self.send("click", self.now)
        self.assertEqual(self.totals(), (1, 1))
        with connect() as db:
            self.assertEqual(
                db.execute("SELECT count(*) n FROM events").fetchone()["n"], 12
            )

    def test_conversion_window(self):
        self.launch()
        with connect() as db:
            db.execute(
                "UPDATE assignments SET assigned_at=now()-interval '34 minutes 30 seconds'"
            )
        first = self.now - timedelta(minutes=34)
        self.send("join", first)
        self.send("join", self.now)
        with self.assertRaises(HTTPException):
            self.send("click", first + timedelta(minutes=31))
        self.assertEqual(self.totals(), (1, 0))
        self.send("click", first + timedelta(minutes=29))
        self.assertEqual(self.totals(), (1, 1))

    def test_manual_stop_and_finalization(self):
        self.launch()
        self.send("join", self.now)
        stop(self.eid, self.owner)
        self.assertIsNone(config(Visit(**PAGE, visitor_id=uuid4()), self.guest))
        self.assertEqual(
            config(self.visit, self.guest)["variant"], self.base["variant"]
        )
        self.assertEqual(report(self.eid, self.owner)["status"], "waiting")
        self.send("click", self.now)
        with connect() as db:
            db.execute("UPDATE experiments SET stopped_at=now()-interval '36 minutes'")
        tick()
        self.assertEqual(report(self.eid, self.owner)["status"], "early")
        with self.assertRaises(HTTPException):
            self.send("click", self.now)
        self.assertEqual(self.totals(), (1, 1))

    def test_plan_requires_time_and_both_groups(self):
        self.launch()
        self.send("join", self.now)
        with connect() as db:
            db.execute(
                "UPDATE experiments SET started_at=now()-interval '8 days',target=1"
            )
        tick()
        self.assertEqual(report(self.eid, self.owner)["status"], "running")
        with connect() as db:
            db.execute(
                "INSERT INTO assignments VALUES (%s,%s,%s,now(),now())",
                (self.eid, uuid4(), "A" if self.base["variant"] == "B" else "B"),
            )
            db.execute("UPDATE experiments SET started_at=now()")
        tick()
        self.assertEqual(report(self.eid, self.owner)["status"], "running")
        with connect() as db:
            db.execute("UPDATE experiments SET started_at=now()-interval '8 days'")
        tick()
        self.assertEqual(report(self.eid, self.owner)["status"], "waiting")
        with connect() as db:
            db.execute("UPDATE experiments SET stopped_at=now()-interval '36 minutes'")
        tick()
        self.assertEqual(report(self.eid, self.owner)["status"], "completed")

    def test_project_ownership_and_duplicate_addresses(self):
        body = ProjectInput(
            name="Мой проект", url="https://EXAMPLE.org/catalog?q=1#item"
        )
        p = add_project(body, self.owner)
        self.assertEqual((p["origin"], p["path"]), ("https://example.org", "/catalog"))
        self.assertEqual(len(projects(self.owner)), 2)
        with self.assertRaises(HTTPException) as exc:
            add_project(
                ProjectInput(name="Дубликат", url="https://example.org/catalog"),
                self.owner,
            )
        self.assertEqual(exc.exception.status_code, 409)
        for url in [
            "http://example.org/",
            "javascript:alert(1)",
            "https://u:pass@example.org",
            "http://localhost:8765/control/",
        ]:
            with self.assertRaises(HTTPException):
                add_project(ProjectInput(name="Недопустимый", url=url), self.owner)
        with self.assertRaises(HTTPException) as exc:
            edit_project("second-0", ProjectEdit(archived=True), self.owner)
        self.assertEqual(exc.exception.status_code, 403)
        with self.assertRaises(HTTPException):
            add_project(body, self.guest)

    def test_sdk_bound_to_page_and_draft(self):
        p = add_project(
            ProjectInput(name="Сайт", url="https://example.com/a"), self.owner
        )
        pid = p["id"]
        draft = create(pid, Draft(**DRAFT), self.owner)
        signal = Diagnosis(project=pid, path="/a", issue="connected")
        with self.assertRaises(HTTPException):
            diagnose(signal, self.guest)
        self.guest.state.source = p["origin"]
        with self.assertRaises(HTTPException):
            diagnose(signal.model_copy(update={"path": "/b"}), self.guest)
        diagnose(signal, self.guest)
        changed = edit_project(
            pid, ProjectEdit(url="https://example.com/b"), self.owner
        )
        self.assertIsNone(changed["connected_at"])
        diagnose(signal.model_copy(update={"path": "/b"}), self.guest)
        with self.assertRaises(HTTPException):
            start(draft["id"], self.owner)
        eid = create(pid, Draft(**DRAFT), self.owner)["id"]
        start(eid, self.owner)
        assignment = config(
            Visit(project=pid, path="/b", visitor_id=uuid4()), self.guest
        )
        self.assertEqual(assignment["experiment_id"], eid)
        self.guest.state.source = "https://another.example"
        with self.assertRaises(HTTPException):
            config(Visit(project=pid, path="/b", visitor_id=uuid4()), self.guest)
        for patch in [
            ProjectEdit(archived=True),
            ProjectEdit(url="https://example.org"),
        ]:
            with self.assertRaises(HTTPException):
                edit_project(pid, patch, self.owner)
        stop(eid, self.owner)
        with self.assertRaises(HTTPException):
            edit_project(pid, ProjectEdit(archived=True), self.owner)
        with connect() as db:
            db.execute(
                "UPDATE experiments SET stopped_at=now()-interval '36 minutes' WHERE id=%s",
                (eid,),
            )
        tick()
        edit_project(pid, ProjectEdit(url="https://example.com/c"), self.owner)
        edit_project(pid, ProjectEdit(archived=True), self.owner)
        self.assertEqual(report(eid, self.owner)["page_url"], "https://example.com/b")

    def test_templates_and_active_project(self):
        self.launch()
        for kind in ("coffee", "shop"):
            p = add_project(ProjectInput(name="Пример", template=kind), self.owner)
            self.assertEqual(p["path"], f"/examples/{kind}/{p['id']}/")
            diagnose(
                Diagnosis(project=p["id"], path=p["path"], issue="connected"),
                self.guest,
            )
            eid = create(p["id"], Draft(**DRAFT), self.owner)["id"]
            with self.assertRaises(HTTPException) as exc:
                start(eid, self.owner)
            self.assertEqual(exc.exception.status_code, 409)
            edit_project(p["id"], ProjectEdit(archived=True), self.owner)
            with self.assertRaises(HTTPException):
                config(
                    Visit(project=p["id"], path=p["path"], visitor_id=uuid4()),
                    self.guest,
                )
            self.assertFalse(
                edit_project(p["id"], ProjectEdit(archived=False), self.owner)[
                    "archived"
                ]
            )
        self.assertEqual(config(self.visit, self.guest)["experiment_id"], self.eid)
