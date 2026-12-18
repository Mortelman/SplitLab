"""Generate synthetic visits through the local SplitLab SDK endpoints."""

import argparse
import json
import os
import random
import sys
import time
from contextlib import contextmanager
from datetime import UTC, datetime
from http.client import HTTPConnection, HTTPException
from uuid import UUID, uuid4

ORIGIN = "http://localhost:8765"


def arguments(argv=None):
    parser = argparse.ArgumentParser(
        description="Симуляция посещений SplitLab на localhost. По умолчанию создаёт отдельный тест у second."
    )
    parser.add_argument(
        "--visitors", type=int, default=1000, help="число посетителей (1000)"
    )
    parser.add_argument(
        "--ctr-a", type=float, default=10, help="вероятность клика A в процентах (10)"
    )
    parser.add_argument(
        "--ctr-b", type=float, default=15, help="вероятность клика B в процентах (15)"
    )
    parser.add_argument(
        "--rate", type=float, default=25, help="максимум посетителей в секунду (25)"
    )
    parser.add_argument(
        "--experiment",
        type=UUID,
        metavar="UUID",
        help="добавить синтетические данные в указанный активный тест. Они останутся в отчёте",
    )
    parser.add_argument(
        "--author",
        choices=["demo", "second"],
        help="владелец указанного --experiment (по умолчанию demo)",
    )
    args = parser.parse_args(argv)
    if args.author and not args.experiment:
        parser.error("--author используется вместе с --experiment")
    if args.visitors < 1:
        parser.error("--visitors должен быть положительным")
    if not 0 <= args.ctr_a <= 100 or not 0 <= args.ctr_b <= 100:
        parser.error("Вероятности клика задаются в процентах от 0 до 100")
    if not 0 < args.rate <= 1000:
        parser.error("--rate должен быть больше 0 и не больше 1000")
    return args


class Client:
    """One local connection. Only the author's client ever receives a cookie."""

    def __init__(self):
        self.conn = HTTPConnection("localhost", 8765, timeout=10)
        self.headers = {"Content-Type": "application/json", "Origin": ORIGIN}

    def request(self, path, body=None, *, method=None):
        self.conn.request(
            method or ("GET" if body is None else "POST"),
            path,
            json.dumps(body) if body is not None else None,
            self.headers,
        )
        response = self.conn.getresponse()
        data = response.read()
        if response.status >= 400:
            detail = response.reason
            if response.getheader("Content-Type", "").startswith("application/json"):
                detail = json.loads(data).get("detail", detail)
            raise RuntimeError(f"{path} → HTTP {response.status} · {detail}")
        if cookie := response.getheader("Set-Cookie"):
            self.headers["Cookie"] = cookie.split(";", 1)[0]
        return json.loads(data)


@contextmanager
def experiment(author, guest, existing):
    projects = author.request("/api/projects")
    project = next(
        (
            p
            for p in projects
            if not p.get("archived")
            and (
                any(e["id"] == str(existing) for e in p["experiments"])
                if existing
                else p["path"] == "/control/"
            )
        ),
        None,
    )
    if not project:
        raise RuntimeError("Проект не найден или перенесён в архив.")
    if "origin" in project:
        guest.headers["Origin"] = project["origin"]
    page = {"project": project["id"], "path": project["path"]}
    active = next(
        (e["id"] for e in project["experiments"] if not e["stopped_at"]), None
    )
    if existing:
        if active != str(existing):
            raise RuntimeError(
                "У выбранного автора нет активного теста с этим UUID на HTTP-стенде."
            )
        yield page, active
        return

    active = next(
        (e["id"] for p in projects for e in p["experiments"] if not e["stopped_at"]),
        None,
    )
    if active:
        raise RuntimeError(
            f"У second уже идёт тест {ORIGIN}/#{active}. Его данные не изменены."
        )
    guest.request("/sdk/diagnostics", {**page, "issue": "connected"})
    draft = author.request(
        f"/api/projects/{project['id']}/experiments",
        {
            "selector": "#consult",
            "change": {"text": "Симуляция · Получить консультацию"},
            "baseline": 0.1,
            "delta": 0.02,
            "days": 7,
        },
    )
    eid = draft["id"]
    path = f"/api/experiments/{eid}"
    try:
        author.request(path + "/start", {})
        yield page, eid
    finally:
        # Never stop a pre-existing experiment. Check for manual stops and a lost start response.
        current = next(
            p["experiments"]
            for p in author.request("/api/projects")
            if p["id"] == project["id"]
        )
        if any(e["id"] == eid and not e["stopped_at"] for e in current):
            author.request(path + "/stop", {})
            print("Набор в симуляции остановлен.")


def visit(guest, page, eid, probabilities):
    visitor = str(uuid4())
    config = guest.request("/sdk/config", {**page, "visitor_id": visitor})
    if not config or config["experiment_id"] != eid:
        raise RuntimeError(
            "Набор остановлен или сменился эксперимент. Генерация прекращена."
        )
    variant = config["variant"]

    def emit(kind):
        guest.request(
            "/sdk/events",
            {
                "event_id": str(uuid4()),
                "experiment_id": eid,
                "visitor_id": visitor,
                "variant": variant,
                "type": kind,
                "occurred_at": datetime.now(UTC).isoformat(),
            },
        )

    emit("join")
    clicked = random.random() < probabilities[variant]
    if clicked:
        emit("click")
    return variant, clicked


def counts(author, eid):
    report = author.request(f"/api/experiments/{eid}/report")
    return {g["variant"]: (g["n"], g["clicks"]) for g in report["groups"]}


def generate(author, guest, args):
    probabilities = {"A": args.ctr_a / 100, "B": args.ctr_b / 100}
    with experiment(author, guest, args.experiment) as (page, eid):
        print(f"Отчёт {ORIGIN}/#{eid}", flush=True)
        before = counts(author, eid)
        sent = {"A": [0, 0], "B": [0, 0]}
        started = time.monotonic()
        last = started
        for i in range(1, args.visitors + 1):
            t = time.monotonic()
            variant, clicked = visit(guest, page, eid, probabilities)
            sent[variant][0] += 1
            sent[variant][1] += int(clicked)
            now = time.monotonic()
            if now - last >= 2 or i == args.visitors:
                print(
                    f"{i}/{args.visitors} посетителей · {now - started:.1f} с",
                    flush=True,
                )
                last = now
            if i < args.visitors:
                time.sleep(max(0, 1 / args.rate - (now - t)))

        after = counts(author, eid)
        for group, (n, clicks) in sent.items():
            ctr = f"{100 * clicks / n:.2f}%" if n else "—"
            print(f"{group} · {n} участников · {clicks} кликнули · {ctr}")
            total, converted = after[group]
            old_n, old_clicks = before[group]
            if (total - old_n, converted - old_clicks) != (n, clicks):
                raise RuntimeError(
                    f"В группе {group} отчёт изменился на {total - old_n} участников и "
                    f"{converted - old_clicks} конверсий. Проверьте параллельные визиты."
                )
        print("Прирост в отчёте совпал с симуляцией.")


def main():
    args = arguments()
    login = (args.author or "demo") if args.experiment else "second"
    if args.experiment:
        print(f"Внимание! В отчёт {login} попадут синтетические данные.")
    password = (
        os.getenv("AUTHOR_PASSWORD", "demo-splitlab")
        if login == "demo"
        else os.getenv("SECOND_PASSWORD", "demo-second")
    )
    author, guest = Client(), Client()
    try:
        author.request("/api/session", {"login": login, "password": password})
        try:
            print(f"Автор {login} · A {args.ctr_a:g}% · B {args.ctr_b:g}%")
            generate(author, guest, args)
        finally:
            author.request("/api/session", method="DELETE")
    finally:
        author.conn.close()
        guest.conn.close()


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        sys.exit("Генерация прервана. Уже принятые события останутся в отчёте.")
    except (RuntimeError, OSError, HTTPException, json.JSONDecodeError) as error:
        sys.exit(f"Ошибка симуляции. {error}")
