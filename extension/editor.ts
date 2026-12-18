import {
  apply,
  integration,
  servers,
  snapshot,
  supported,
  type Change,
} from "../shared/dom";

async function open() {
  const existing = document.getElementById("splitlab-panel");
  if (existing) {
    existing.dispatchEvent(new Event("slclose"));
    return;
  }
  const host = document.createElement("div");
  host.id = "splitlab-panel";
  document.body.append(host);
  const local = servers.includes(location.origin);
  const ui = host.attachShadow({ mode: local ? "open" : "closed" });
  const site = Array.from(document.scripts)
    .filter((s) => s.src && new URL(s.src).pathname === "/sdk.js")
    .map(integration)
    .find(Boolean);
  const base = site?.server || servers[0];
  async function action(draft?: unknown) {
    const result = await chrome.runtime.sendMessage({ ...site, draft });
    if (result.error) throw new Error(result.error);
    return result;
  }
  ui.innerHTML = `
 <style>
 :host{position:fixed;right:18px;top:18px;z-index:2147483647}
 *{box-sizing:border-box;font:14px/1.45 system-ui;color:#162037}
 section{background:white;border:1px solid #e0e5ee;box-shadow:0 12px 64px #16204730;border-radius:20px;padding:22px;width:min(342px,92vw);max-height:93vh;overflow:auto}
 header,.row{display:flex;align-items:center;gap:8px}header{justify-content:space-between}strong{font-size:21px;font-weight:750;letter-spacing:-.7px}
 button,input,select,a{border-radius:9px;padding:10px 12px;width:100%;border:1px solid #d5dbeb;background:white;min-width:0}
 button,a{font-weight:600;cursor:pointer;background:#eff2ff;color:#334ac6;border:0;text-decoration:none;text-align:center}
 button:hover{filter:brightness(.95)}#close{width:32px;padding:5px}
 label{display:block;color:#546176;font-size:12px;margin:12px 0 5px}
 .row label{min-width:0;flex:1}
 input,select{margin-top:5px}input[type=color]{height:43px;padding:5px}
 #start,a,.chosen{background:#4055ed;color:white}#start,a{display:block;margin-top:12px}
 small,p{display:block;font-size:13px;color:#58657d}small{padding:9px 0;word-break:break-all}#error{color:#bb352b}
 [hidden]{display:none!important}
 </style>
 <section><header><strong>SplitLab</strong><button id="close" aria-label="Закрыть">✕</button></header>
 <p id="status">Проверяем подключение…</p>
 <div id="body" hidden>
 <button id="pick">Выбрать кнопку</button><small id="selector"></small>
 <form hidden>
 <label>Изменение<select id="type"><option value="text">Текст кнопки</option><option value="color">Цвет фона</option></select></label>
 <input id="value" aria-label="Вариант B" maxlength="100" value="Получить консультацию" required>
 <label>Предпросмотр</label>
 <div class="row"><button id="a" type="button" class="chosen">A · Исходный</button><button id="b" type="button">B · Новый</button></div>
 <div class="row"><label>База, %<input id="base" type="number" step="any" min=".01" max="99.99" value="10" required></label>
 <label>Эффект, п.п.<input id="delta" type="number" step="any" min=".01" value="2" required></label>
 <label>Дней<input id="days" type="number" min="1" max="30" value="7" required></label></div>
 <button id="start">Запустить тест</button></form></div>
 <p id="error" role="alert"></p><a href="/" target="_blank" rel="noopener" hidden>Открыть SplitLab ↗</a></section>`;
  const get = (selector: string) => ui.querySelector<HTMLElement>(selector)!;
  const input = (id: string) => ui.querySelector<HTMLInputElement>("#" + id)!;
  const status = get("#status"),
    error = get("#error"),
    form = ui.querySelector("form")!,
    link = ui.querySelector("a")!;
  let suggested = "Получить консультацию";
  let restore = () => {},
    selector = "",
    target: HTMLElement | undefined,
    preview = false;
  const cleanup = () => {
    restore();
    document.removeEventListener("click", pick, true);
    host.remove();
  };
  get("#close").onclick = cleanup;
  host.addEventListener("slclose", cleanup);
  const change = (): Change =>
    input("type").value === "text"
      ? { text: input("value").value }
      : { color: input("value").value };
  function show(b: boolean) {
    restore();
    preview = b;
    if (b && target) apply(target, change());
    get("#a").classList.toggle("chosen", !b);
    get("#b").classList.toggle("chosen", b);
  }
  function pick(e: MouseEvent) {
    if (e.target === host) return;
    e.preventDefault();
    e.stopImmediatePropagation();
    const el = e.target as HTMLElement;
    if (!supported(el)) {
      error.textContent = "Выберите ссылку или кнопку с простым текстом.";
      return;
    }
    selector = el.id ? "#" + CSS.escape(el.id) : el.localName;
    if (document.querySelectorAll(selector).length !== 1) {
      error.textContent =
        "Селектор не уникален. Выберите кнопку с уникальным id.";
      return;
    }
    target = el;
    restore = snapshot(el);
    show(false);
    document.removeEventListener("click", pick, true);
    get("#selector").textContent = selector + " · " + el.textContent;
    status.textContent = "Настройте вариант B";
    error.textContent = "";
    form.hidden = false;
  }
  get("#pick").onclick = () => {
    restore();
    form.hidden = true;
    status.textContent = "Нажмите на кнопку на странице";
    document.addEventListener("click", pick, true);
  };
  get("#a").onclick = () => show(false);
  get("#b").onclick = () => show(true);
  input("type").onchange = () => {
    const value = input("value");
    value.type = input("type").value;
    value.value = value.type === "color" ? "#4055ed" : suggested;
    show(true);
  };
  input("value").oninput = () => show(preview);
  function report(id: string) {
    restore();
    get("#body").hidden = true;
    link.href = base + "/#" + id;
    link.textContent = "Открыть отчёт ↗";
    link.hidden = false;
    status.textContent =
      "Идёт набор участников. Проверьте лендинг в другом профиле браузера.";
  }
  try {
    link.href = base + "/";
    if (!site)
      throw new Error(
        "Подключите эту страницу. Создайте проект и вставьте код SDK на сайт.",
      );
    const current = await action();
    if (current.id) {
      report(current.id);
      if (current.other)
        status.textContent =
          "Сейчас идёт набор в другом проекте. Сначала остановите его.";
      return;
    }
    if (current.template === "coffee") suggested = "Хочу латте";
    if (current.template === "shop") suggested = "Купить лампу";
    if (current.template === "custom") suggested = "Узнать больше";
    input("value").value = suggested;
    status.textContent = current.name + " · Новый эксперимент";
    get("#body").hidden = false;
    form.onsubmit = async (e) => {
      e.preventDefault();
      error.textContent = "";
      const start = ui.querySelector<HTMLButtonElement>("#start")!;
      start.disabled = true;
      try {
        if (
          document.querySelectorAll(selector).length !== 1 ||
          document.querySelector(selector) !== target
        )
          throw new Error("Выберите кнопку заново.");
        const draft = await action({
          selector,
          change: change(),
          baseline: +input("base").value / 100,
          delta: +input("delta").value / 100,
          days: +input("days").value,
        });

        report(draft.id);
      } catch (err) {
        error.textContent = (err as Error).message;
      } finally {
        start.disabled = false;
      }
    };
  } catch (err) {
    status.textContent = (err as Error).message;
    link.hidden = false;
  }
}
void open();
