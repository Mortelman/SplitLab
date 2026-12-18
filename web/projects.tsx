import { useEffect, useRef, useState } from "react";
import { api, type Project } from "../shared/api";

const kinds = {
  coffee: "Кофейня",
  shop: "Магазин",
  school: "Школа дизайна",
  custom: "Свой сайт",
};
const presets = { coffee: "Зерно", shop: "Люмен", school: "Форма", custom: "" };
type Kind = Project["template"];
const address = (project: Project) => project.origin + project.path;
const pending = (p: Project) => p.experiments.some((e) => !e.finalized);

function Status({ p }: { p: Project }) {
  const running = p.experiments.some((e) => !e.stopped_at);
  return (
    <span
      className={"pill " + (!p.archived && p.connected_at ? "running" : "")}
    >
      {p.archived
        ? "В архиве"
        : running
          ? "Идёт набор"
          : p.connected_at
            ? "SDK подключён"
            : "Ожидаем SDK"}
    </span>
  );
}
function Cover({ kind }: { kind: Kind }) {
  return (
    <div className={"cover " + kind} aria-hidden="true">
      {kind === "school" ? (
        <div className="sculpture">
          {Array.from({ length: 16 }, (_, i) => (
            <i
              key={i}
              style={{
                transform:
                  "translateY(" + i * 4 + "px) rotate(" + i * 5 + "deg)",
              }}
            />
          ))}
        </div>
      ) : kind === "custom" ? (
        <div className="globe">
          <i />
          <i />
        </div>
      ) : (
        <img src={"/" + kind + ".svg"} alt="" />
      )}
    </div>
  );
}

export function ProjectList({
  projects,
  onCreate,
}: {
  projects: Project[];
  onCreate: (type: Kind) => void;
}) {
  const [archive, setArchive] = useState(false);
  const visible = projects.filter((p) => p.archived === archive).reverse();
  return (
    <>
      <div className="between page-title">
        <h1>Мои проекты</h1>
        <button onClick={() => onCreate("custom")}>＋ Создать проект</button>
      </div>
      <div className="tabs">
        {[false, true].map((a) => (
          <button
            key={String(a)}
            aria-pressed={a === archive}
            onClick={() => setArchive(a)}
          >
            {a ? "Архив" : "Все проекты"}{" "}
            <span>{projects.filter((p) => p.archived === a).length}</span>
          </button>
        ))}
      </div>
      <div className="catalog">
        {visible.map((p) => (
          <article key={p.id} className="card">
            <a
              href={"#project/" + p.id}
              className="coverLink"
              aria-label={"Проект " + p.name}
            >
              <Cover kind={p.template} />
              <div className="coverLabel">{kinds[p.template]}</div>
            </a>
            <div className="info">
              <div className="between">
                <a className="projectName" href={"#project/" + p.id}>
                  {p.name}
                </a>
                <Status p={p} />
              </div>
              <div className="siteAddress" title={address(p)}>
                {address(p)}
              </div>
              <div className="between cardBase">
                <span>Эксперименты · {p.experiments.length}</span>
                <a href={"#project/" + p.id}>Открыть →</a>
              </div>
            </div>
          </article>
        ))}
        {!archive && (
          <article className="samples">
            <span className="kicker">БЫСТРЫЙ СТАРТ</span>
            <h2>Попробуйте на примере</h2>
            <p>Выберите готовую страницу. Скрипт SplitLab уже встроен.</p>
            {(["coffee", "shop"] as const).map((t) => (
              <button key={t} onClick={() => onCreate(t)}>
                <Cover kind={t} />
                <span>
                  {kinds[t]} «{presets[t]}»
                </span>
                <span>＋</span>
              </button>
            ))}
          </article>
        )}
        {archive && visible.length === 0 && (
          <p>Здесь появятся проекты, которые вы отправите в архив.</p>
        )}
      </div>
    </>
  );
}

export function ProjectForm({
  project,
  initial,
  close,
  done,
}: {
  project?: Project;
  initial: Kind;
  close: () => void;
  done: (id: string) => void;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  const [type, setType] = useState(initial),
    [name, setName] = useState(project?.name ?? presets[initial]);
  const [url, setUrl] = useState(project ? address(project) : "");
  const [busy, setBusy] = useState(false),
    [error, setError] = useState("");
  const locked = project && pending(project);
  useEffect(() => {
    ref.current?.showModal();
  }, []);
  async function save(archive = false) {
    setBusy(true);
    setError("");
    try {
      const body = archive
        ? { archived: !project!.archived }
        : {
            name: name.trim(),
            ...(!project && { template: type }),
            ...(type === "custom" && !locked && { url: url.trim() }),
          };
      const result = await api<Project>(
        project ? "projects/" + project.id : "projects",
        body,
        project ? "PATCH" : "POST",
      );
      done(result.id);
    } catch (e) {
      setError((e as Error).message);
      setBusy(false);
    }
  }
  return (
    <dialog ref={ref} onCancel={close}>
      <form
        onSubmit={(e) => {
          e.preventDefault();
          void save();
        }}
      >
        <div className="between">
          <h2>{project ? "Настройки проекта" : "Новый проект"}</h2>
          <button
            className="textBtn"
            type="button"
            aria-label="Закрыть"
            onClick={close}
          >
            ✕
          </button>
        </div>
        {!project && (
          <div className="choices">
            {(["custom", "coffee", "shop"] as const).map((t) => (
              <button
                key={t}
                aria-pressed={type === t}
                type="button"
                onClick={() => {
                  if (!name || name === presets[type]) setName(presets[t]);
                  setType(t);
                  setError("");
                }}
              >
                {kinds[t]}
              </button>
            ))}
          </div>
        )}
        <label>
          Название проекта
          <input
            required
            maxLength={80}
            placeholder="Название сайта или кампании"
            value={name}
            onChange={(e) => setName(e.target.value)}
          />
        </label>
        {type === "custom" ? (
          <>
            <label>
              Адрес страницы
              <input
                type="url"
                required
                maxLength={2048}
                value={url}
                disabled={locked}
                onChange={(e) => setUrl(e.target.value)}
                placeholder="https://example.com/promo"
              />
            </label>
            <p>
              Укажите HTTPS-страницу или локальный адрес на другом порту.
              Параметры запроса и фрагмент будут удалены.
            </p>
          </>
        ) : (
          <p>
            Страница «{presets[type]}» со встроенным SDK. Откройте её из
            кабинета для подтверждения подключения.
          </p>
        )}
        {locked && (
          <p>
            Пока идёт набор или ожидаются события, можно менять только название.
          </p>
        )}
        {error && <p role="alert">{error}</p>}
        <div className="between actions">
          {project ? (
            <button
              className="textBtn"
              type="button"
              disabled={busy || locked}
              onClick={() => void save(true)}
            >
              {project.archived ? "Восстановить" : "В архив"}
            </button>
          ) : (
            <button className="textBtn" type="button" onClick={close}>
              Отмена
            </button>
          )}
          <button disabled={busy || !name.trim()}>
            {project ? "Сохранить" : "Создать проект"}
          </button>
        </div>
      </form>
    </dialog>
  );
}

export function ProjectHeader({
  p,
  list,
  edit,
  reportId,
}: {
  p: Project;
  list: Project[];
  edit: () => void;
  reportId?: string;
}) {
  const [copy, setCopy] = useState("Копировать код");
  const active = list
    .flatMap((item) => item.experiments)
    .find((e) => !e.stopped_at && e.project !== p.id);
  const code =
    '<script defer src="' +
    location.origin +
    '/sdk.js" data-project="' +
    p.id +
    '"></script>';
  return (
    <>
      <a className="back" href="#projects">
        ← Мои проекты
      </a>
      <div className="toolbar">
        <div>
          <div className="row">
            <strong>{p.name}</strong>
            <Status p={p} />
          </div>
          <div className="siteAddress">{address(p)}</div>
        </div>
        <div className="row">
          <button className="outline" onClick={edit}>
            Настройки
          </button>
          {!p.archived && (
            <a
              href={address(p)}
              className="button"
              target="_blank"
              rel="noopener noreferrer"
            >
              Открыть лендинг ↗
            </a>
          )}
        </div>
      </div>
      {p.archived ? (
        <p>
          Проект в архиве. Для возобновления работы восстановите его в
          настройках.
        </p>
      ) : (
        <>
          {active && (
            <p className="notice">
              В другом проекте уже идёт набор. Для нового запуска сначала
              остановите <a href={"#" + active.id}>активный тест</a>.
            </p>
          )}
          {p.template === "custom" && (
            <details className="install" open={!p.connected_at}>
              <summary>Код подключения SDK</summary>
              <p>
                Вставьте тег перед закрывающим &lt;/head&gt; и откройте
                страницу. Статус обновится автоматически после первого сигнала.
              </p>
              <code>{code}</code>
              <button
                className="outline"
                onClick={async () => {
                  try {
                    await navigator.clipboard.writeText(code);
                    setCopy("Скопировано");
                  } catch {
                    setCopy("Выделите код вручную");
                  }
                }}
              >
                {copy}
              </button>
              <p className="foot">
                Скрипт загружается с этого компьютера. Для внешнего сайта
                браузеру может понадобиться разрешение на доступ к локальной
                сети.
              </p>
            </details>
          )}
          {!reportId && (
            <article className="startGuide">
              <div>
                <span className="kicker">ПЕРВЫЙ ЭКСПЕРИМЕНТ</span>
                <h2>Настройте вариант B</h2>
                <ol>
                  <li>
                    {p.connected_at
                      ? "Откройте лендинг."
                      : "Откройте страницу с установленным SDK."}
                  </li>
                  <li>
                    Вызовите SplitLab в Chrome через <kbd>Alt + Shift + S</kbd>.
                  </li>
                  <li>
                    Выберите кнопку, измените текст или цвет и запустите тест.
                  </li>
                </ol>
                <p>
                  Для проверки кликов откройте страницу в отдельном профиле без
                  входа.
                </p>
              </div>
              <Cover kind={p.template} />
            </article>
          )}
        </>
      )}
      {!!reportId && (
        <div className="history">
          <label>
            История запусков{" "}
            <select
              aria-label="Эксперимент"
              value={reportId}
              onChange={(e) => (location.hash = e.target.value)}
            >
              {p.experiments.map((e, i) => (
                <option key={e.id} value={e.id}>
                  № {p.experiments.length - i} ·{" "}
                  {new Date(e.started_at).toLocaleString("ru-RU")} ·{" "}
                  {"text" in e.change ? "Текст" : "Фон"}
                </option>
              ))}
            </select>
          </label>
        </div>
      )}
    </>
  );
}
