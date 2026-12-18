"""Run against the local Compose stack. Writes to the second (control) account only."""

import os
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from playwright.sync_api import expect, sync_playwright

ROOT = "http://localhost:8765"
PAGE = ROOT + "/control/"
EXT = Path("dist/extension").resolve()


def exercise(p, profile):
    author = p.chromium.launch_persistent_context(
        profile,
        channel="chromium",
        headless=False,
        args=[
            "--ozone-platform=x11",
            f"--disable-extensions-except={EXT}",
            f"--load-extension={EXT}",
        ],
    )
    author.set_default_timeout(6000)
    worker = (
        author.service_workers[0]
        if author.service_workers
        else author.wait_for_event("serviceworker")
    )
    assert worker.url.endswith("/worker.js")
    assert worker.evaluate("chrome.action.onClicked.hasListeners()")
    print("Chromium", author.browser.version, worker.url)
    app = author.new_page()
    app.goto(ROOT)
    app.get_by_label("Логин").fill("second")
    app.get_by_label("Пароль").fill(os.getenv("SECOND_PASSWORD", "demo-second"))
    app.get_by_role("button", name="Войти").click()
    app.get_by_role("heading", name="Мои проекты").wait_for()
    app.screenshot(path="/tmp/sl-projects.png", full_page=True)
    projects = author.request.get(ROOT + "/api/projects").json()
    assert all(t["stopped_at"] for item in projects for t in item["experiments"]), (
        "A control experiment is already running"
    )
    coffee = os.getenv("SPLITLAB_COFFEE") == "1"
    shop = os.getenv("SPLITLAB_SHOP") == "1"
    if shop:
        app.get_by_role("button", name="Магазин «Люмен»").click()
        app.locator("dialog").get_by_role("button", name="Создать проект").click()
        original = "В корзину · 6 900 ₽"
    elif coffee:
        app.get_by_role("button", name="Кофейня «Зерно»").click()
        app.locator("dialog").get_by_role("button", name="Создать проект").click()
        original = "Заказать латте · 320 ₽"
    else:
        app.locator("article.card").filter(has_text="/control/").get_by_text(
            "Открыть →"
        ).click()
        original = "Отправить"
    app.get_by_text("Открыть лендинг").wait_for()
    url = app.get_by_text("Открыть лендинг").get_attribute("href")
    if shop:
        assert "/examples/shop/" in url
    elif coffee:
        assert "/examples/coffee/" in url
    else:
        assert url == PAGE
    with author.expect_page() as tab:
        app.get_by_text("Открыть лендинг").click()
    page = tab.value
    page.wait_for_load_state("networkidle")
    page.screenshot(path="/tmp/sl-landing.png")
    page.bring_to_front()
    assert not page.locator("#splitlab-panel").count()
    subprocess.run(
        [
            "xdotool",
            "search",
            "--onlyvisible",
            "--name",
            "Chrome",
            "windowfocus",
            "--sync",
        ],
        check=True,
    )
    subprocess.run(["xdotool", "key", "alt+shift+s"], check=True)
    page.locator("#pick").click()
    button = page.locator("#consult")
    button.click()
    page.locator("#b").click()
    expect(button).to_have_text(
        "Купить лампу" if shop else "Хочу латте" if coffee else "Получить консультацию"
    )
    page.screenshot(path="/tmp/sl-editor.png")
    for _ in range(10):
        button.click()
    page.locator("#a").click()
    expect(button).to_have_text(original)
    page.locator("#type").select_option("color")
    expect(button).to_have_css("background-color", "rgb(64, 85, 237)")
    page.locator("#type").select_option("text")
    if coffee:
        page.locator("#value").fill("Хочу латте")
    page.locator("#start").click()
    link = page.get_by_text("Открыть отчёт")
    link.wait_for()
    expect(button).to_have_text(original)
    eid = link.get_attribute("href").split("#")[1]
    endpoint = ROOT + "/api/experiments/" + eid

    def report():
        response = author.request.get(endpoint + "/report")
        assert response.ok, response.text()
        return response.json()

    try:
        assert report()["target"] == 3841
        assert report()["comparison"] is None
        assert sum(g["n"] for g in report()["groups"]) == 0
        browser = p.chromium.launch()
        guest = browser.new_context()
        assert guest.request.get(endpoint + "/report").status == 401
        assert guest.request.post(
            ROOT + "/api/session",
            data={
                "login": "demo",
                "password": os.getenv("AUTHOR_PASSWORD", "demo-splitlab"),
            },
        ).ok
        assert guest.request.get(endpoint + "/report").status == 403
        assert guest.request.post(endpoint + "/stop", data={}).status == 403
        variants = set()
        for i in range(12):
            visitor = browser.new_context()
            landing = visitor.new_page()
            landing.set_default_timeout(5000)
            with landing.expect_response("**/sdk/events") as join:
                landing.goto(url + "?ignore=private#hidden")
            assert join.value.ok, (join.value.status, join.value.text())
            assert "private" not in join.value.request.post_data
            label = landing.locator("#consult").inner_text()
            variants.add(label)
            with landing.expect_response("**/sdk/events") as click:
                landing.locator("#consult").click()
            assert click.value.ok, click.value.text()
            expect(
                landing.locator("output" if coffee or shop else "#thanks")
            ).to_contain_text("Готово")
            landing.reload(wait_until="networkidle")
            expect(landing.locator("#consult")).to_have_text(label)
            with landing.expect_response("**/sdk/events") as repeat:
                landing.locator("#consult").click()
            assert repeat.value.ok
            visitor.close()
            if len(variants) == 2:
                break
        data = report()
        print("Visitor check", variants, data["groups"])
        assert sum(g["n"] for g in data["groups"]) == i + 1
        assert sum(g["clicks"] for g in data["groups"]) == i + 1
        if shop and os.getenv("SPLITLAB_TRAFFIC") == "1":
            subprocess.run(
                [
                    sys.executable,
                    "scripts/traffic.py",
                    "--author",
                    "second",
                    "--experiment",
                    eid,
                    "--visitors",
                    "1000",
                    "--rate",
                    "60",
                ],
                check=True,
            )
            data = report()
            assert sum(g["n"] for g in data["groups"]) == i + 1001
        app.goto(ROOT + "/#" + eid)
        app.get_by_text("Остановить набор").wait_for()
        app.reload(wait_until="networkidle")
        app.screenshot(path="/tmp/sl-report.png", full_page=True)
        fallback = browser.new_page()
        fallback.route("**/sdk/config", lambda route: route.fulfill(status=500))
        fallback.goto(url, wait_until="networkidle")
        expect(fallback.locator("#consult")).to_have_text(original)
        fallback.locator("#consult").click()
        expect(
            fallback.locator("output" if coffee or shop else "#thanks")
        ).to_contain_text("Готово")
        assert report()["groups"] == data["groups"]
        app.on("dialog", lambda dialog: dialog.accept())
        app.get_by_text("Остановить набор").click()
        app.get_by_text("Ожидание событий").wait_for()
        new = browser.new_page()
        new.goto(url, wait_until="networkidle")
        expect(new.locator("#consult")).to_have_text(original)
        assert report()["groups"] == data["groups"]
        browser.close()
    finally:
        if report()["status"] == "running":
            author.request.post(endpoint + "/stop", data={})
    author.close()


if __name__ == "__main__":
    with sync_playwright() as playwright, TemporaryDirectory() as profile:
        exercise(playwright, profile)
    print("Browser checks passed")
