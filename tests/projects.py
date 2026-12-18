"""Cross-origin project integration on a temporary customer site and the control account."""

import os
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory

from playwright.sync_api import expect, sync_playwright

ROOT = "http://localhost:8765"
EXT = Path("dist/extension").resolve()


class Site(BaseHTTPRequestHandler):
    script = ""

    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        self.wfile.write(
            f"""<!doctype html><title>Страница клиента</title>{self.script}
            <button id="order">Заказать</button>""".encode()
        )


def check(p, profile, url):
    context = p.chromium.launch_persistent_context(
        profile,
        channel="chromium",
        args=[f"--disable-extensions-except={EXT}", f"--load-extension={EXT}"],
    )
    context.set_default_timeout(6500)
    app = context.new_page()
    app.goto(ROOT)
    app.get_by_label("Логин").fill("second")
    app.get_by_label("Пароль").fill(os.getenv("SECOND_PASSWORD", "demo-second"))
    app.get_by_role("button", name="Войти").click()
    app.get_by_text("Мои проекты", exact=True).wait_for()
    app.get_by_role("button", name="Создать проект").click()
    app.get_by_label("Название проекта").fill("Стенд SDK")
    app.get_by_label("Адрес страницы").fill(url + "?ignore=1#test")
    app.locator("dialog").get_by_role("button", name="Создать проект").click()
    app.locator(".install code").wait_for()
    Site.script = app.locator(".install code").inner_text()
    pid = app.url.split("/")[-1]
    assert pid in Site.script
    assert app.locator(".toolbar a").get_attribute("href") == url
    app.screenshot(path="/tmp/sl-snippet.png", full_page=True)
    with context.expect_page() as tab:
        app.get_by_text("Открыть лендинг").click()
    customer = tab.value
    customer.wait_for_load_state("networkidle")
    expect(app.locator(".toolbar .pill")).to_have_text("SDK подключён", timeout=9000)
    app.get_by_text("Настройки", exact=True).click()
    app.get_by_label("Название проекта").fill("Проверка SDK")
    app.get_by_label("Адрес страницы").fill(url + "new")
    app.get_by_text("Сохранить", exact=True).click()
    expect(app.locator(".toolbar .pill")).to_have_text("Ожидаем SDK")
    with customer.expect_response("**/sdk/config") as wrong:
        customer.reload()
    assert wrong.value.status == 403
    app.get_by_text("Настройки", exact=True).click()
    app.get_by_text("В архив", exact=True).click()
    app.get_by_text("Проект в архиве.", exact=False).wait_for()
    with customer.expect_response("**/sdk/config") as archived:
        customer.goto(url + "new")
    assert archived.value.status == 403
    app.get_by_text("Настройки", exact=True).click()
    app.get_by_text("Восстановить", exact=True).click()
    with customer.expect_response("**/sdk/config") as restored:
        customer.reload()
    assert restored.value.ok
    expect(app.locator(".toolbar .pill")).to_have_text("SDK подключён", timeout=9000)
    assert context.request.patch(
        ROOT + "/api/projects/" + pid, data={"archived": True}
    ).ok
    context.close()


if __name__ == "__main__":
    with (
        ThreadingHTTPServer(("127.0.0.1", 0), Site) as server,
        TemporaryDirectory() as profile,
        sync_playwright() as p,
    ):
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            check(p, profile, "http://127.0.0.1:" + str(server.server_port) + "/")
        finally:
            server.shutdown()
    print("Custom SDK, URL change, archive and restore passed")
