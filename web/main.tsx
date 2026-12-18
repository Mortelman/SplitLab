import { createRoot } from "react-dom/client";
import { useEffect, useState } from "react";
import { api, ApiError, type Project, type Report } from "../shared/api";
import "./style.css";

const num = (n: number) =>
  n.toLocaleString("ru-RU", { maximumFractionDigits: 2 });
const signed = (n: number) => (n > 0 ? "+" : "") + num(n * 100);
const date = (s: string) =>
  new Date(s).toLocaleString("ru-RU", {
    day: "numeric",
    month: "short",
    hour: "2-digit",
    minute: "2-digit",
  });
const labels = {
  running: "Идёт набор",
  waiting: "Ожидание событий",
  early: "Остановлен досрочно",
  completed: "Завершён по плану",
};

function Brand() {
  return (
    <div className="brand">
      <svg width="35" height="35" viewBox="0 0 36 36" aria-hidden="true">
        <rect width="36" height="36" rx="11" fill="#4355ed" />
        <path
          d="M8 18h5c6 0 5-9 11-9h4M8 18h5c6 0 5 9 11 9h4"
          stroke="white"
          fill="none"
          strokeWidth="3.5"
        />
      </svg>
      SplitLab
    </div>
  );
}

function Plot() {
  return (
    <svg
      viewBox="0 0 460 260"
      role="img"
      aria-label="Иллюстрация двух вариантов A и B"
    >
      {Array.from({ length: 26 }, (_, i) => (
        <path
          key={i}
          d={`M-8 ${143 + i * 3} C150 ${145 + i * 3} 210 ${18 + i * 9} 300 ${68 + i * 4} S390 ${120 - i * 3} 480 ${64 - i * 2}`}
          stroke="#b8c2ff"
          opacity={0.4 + i * 0.02}
          strokeWidth="1.4"
          fill="none"
        />
      ))}
      {Array.from({ length: 23 }, (_, i) => (
        <path
          key={i}
          d={`M-8 ${211 - i * 3} C170 ${250 - i * 9} 198 ${-40 + i * 6} 315 ${123 + i * 4} S410 ${220 - i * 3} 480 ${152 - i * 2}`}
          stroke="#9effde"
          strokeWidth="1.5"
          opacity={0.55 + i * 0.02}
          fill="none"
        />
      ))}
    </svg>
  );
}

function Login() {
  const [error, setError] = useState(""),
    [busy, setBusy] = useState(false);
  return (
    <main className="login">
      <section className="pitch">
        <Brand />
        <h1>
          Одна кнопка.
          <br />
          Два варианта.
        </h1>
        <p>Запускайте A/B-тесты на лендинге и сравнивайте конверсию в клик.</p>
        <Plot />
      </section>
      <form
        onSubmit={async (e) => {
          e.preventDefault();
          setBusy(true);
          try {
            await api(
              "session",
              Object.fromEntries(new FormData(e.currentTarget)),
            );
            location.replace("/");
            location.reload();
          } catch (err) {
            setError((err as Error).message);
            setBusy(false);
          }
        }}
      >
        <span className="kicker">КАБИНЕТ АВТОРА</span>
        <h2>Вход в SplitLab</h2>
        <label>
          Логин
          <input
            name="login"
            autoComplete="username"
            required
            placeholder="Имя пользователя"
          />
        </label>
        <label>
          Пароль
          <input
            name="password"
            type="password"
            autoComplete="current-password"
            required
            placeholder="Введите пароль"
          />
        </label>
        {error && <p role="alert">{error}</p>}
        <button disabled={busy}>
          {busy ? "Входим…" : "Войти"} <span>→</span>
        </button>
      </form>
    </main>
  );
}

function Results({
  report: r,
  refresh,
}: {
  report: Report;
  refresh: () => void;
}) {
  const c = r.comparison;
  const [error, setError] = useState("");
  const preliminary = ["waiting", "running"].includes(r.status);
  return (
    <>
      <div className="reporthead">
        <div>
          <span className="kicker">ОТЧЁТ ПО ЭКСПЕРИМЕНТУ</span>
          <h1>
            {"text" in r.change ? "Текст кнопки" : "Цвет кнопки"}{" "}
            <code>{r.selector}</code>
          </h1>
          <div className="meta">
            <span className={"pill " + r.status}>{labels[r.status]}</span>
            <span>Старт {date(r.started_at)}</span>
            <span>От {r.days} дн.</span>
          </div>
        </div>
        {r.status === "running" && (
          <button
            className="outline"
            onClick={async () => {
              if (
                !confirm(
                  "Остановить набор новых участников? Возобновить этот тест будет нельзя.",
                )
              )
                return;
              try {
                await api("experiments/" + r.id + "/stop", {});
                refresh();
              } catch (err) {
                setError((err as Error).message);
              }
            }}
          >
            Остановить набор
          </button>
        )}
      </div>
      {error && <p role="alert">{error}</p>}
      <div className="groups">
        {r.groups.map((g) => (
          <article key={g.variant} className={g.variant}>
            <div className="row">
              <strong className="letter">{g.variant}</strong>
              <b>
                {g.variant === "A"
                  ? "Исходная кнопка"
                  : "text" in r.change
                    ? r.change.text
                    : r.change.color}
              </b>
            </div>
            <div className="value">
              {g.n ? num((g.clicks / g.n) * 100) + "%" : "—"}
            </div>
            <span>Конверсия в клик</span>
            <div className="stats">
              <div>
                <b>{num(g.n)}</b>Участники
              </div>
              <div>
                <b>{num(g.clicks)}</b>Кликнули
              </div>
            </div>
            <progress value={g.n} max={r.target} />
            <div className="between">
              <span>Набор группы</span>
              {num(g.n)} / {num(r.target)}
            </div>
          </article>
        ))}
      </div>
      <article className="summary">
        <div className="between">
          <h2>Эффект B относительно A</h2>
          <small>
            {preliminary ? "Предварительный результат" : "Итоговый результат"}
          </small>
        </div>
        {c ? (
          <>
            <div className="row">
              <strong>{signed(c.effect)} п.п.</strong>95% интервал от{" "}
              {signed(c.low)} до {signed(c.high)} п.п.
            </div>
            {c.low <= 0 && c.high >= 0 && (
              <p>Данные не позволяют установить направление эффекта.</p>
            )}
          </>
        ) : (
          <p>
            Недостаточно данных. Нужен хотя бы один участник в каждой группе.
          </p>
        )}
        {r.status === "waiting" && (
          <p>
            Набор закрыт. Итог будет зафиксирован через 35 минут после
            остановки.
          </p>
        )}
        {r.imbalance && (
          <p role="alert">
            Распределение отличается от 50/50. Проверьте качество данных.
          </p>
        )}
        {r.issues.map((i) => (
          <p role="alert" key={i}>
            {i === "missing"
              ? "Кнопка не найдена"
              : "На странице несколько совпадений"}
          </p>
        ))}
      </article>
      <p className="foot">
        План на группу — {num(r.target)} чел. · Базовая конверсия{" "}
        {num(r.baseline * 100)}% · Минимальный эффект {num(r.delta * 100)} п.п.
      </p>
    </>
  );
}

function Dashboard() {
  const [project, setProject] = useState<Project | null>(null),
    [report, setReport] = useState<Report | null>(null);
  const [error, setError] = useState(""),
    [guest, setGuest] = useState(false),
    [version, update] = useState(0);
  useEffect(() => {
    let current = true;
    let timer: number;
    async function load() {
      try {
        const [p] = await api<Project[]>("projects");
        const id = location.hash.slice(1) || p.experiments[0]?.id;
        const r = id
          ? await api<Report>("experiments/" + id + "/report")
          : null;
        if (current) {
          setProject(p);
          setReport(r);
          setError("");
        }
      } catch (err) {
        if (!current) return;
        if (err instanceof ApiError && err.status === 401) {
          setGuest(true);
          return;
        }
        setError("Не удалось обновить данные. " + (err as Error).message);
      }
      if (current) timer = window.setTimeout(load, 4000);
    }
    void load();
    const change = () => {
      setReport(null);
      update((v) => v + 1);
    };
    window.addEventListener("hashchange", change);
    return () => {
      current = false;
      clearTimeout(timer);
      window.removeEventListener("hashchange", change);
    };
  }, [version]);
  if (guest) return <Login />;
  if (!project)
    return (
      <div className="loading">
        {error || "Открываем проект…"} {error && <a href="/">К проекту</a>}
      </div>
    );
  return (
    <>
      <header>
        <nav>
          <Brand />
          <div className="row">
            <span>{project.owner}</span>
            <button
              className="outline"
              onClick={async () => {
                await api("session", undefined, "DELETE");
                location.href = "/";
                location.reload();
              }}
            >
              Выйти
            </button>
          </div>
        </nav>
      </header>
      <main className="workspace">
        <div className="toolbar">
          <div className="row">
            <strong>Форма</strong>
            <span className="secondary">
              {project.connected_at ? "SDK подключён" : "Ожидаем SDK"}
            </span>
          </div>
          <div className="row">
            {report && (
              <select
                aria-label="Эксперимент"
                value={report.id}
                onChange={(e) => (location.hash = e.target.value)}
              >
                {project.experiments.map((e, i) => (
                  <option key={e.id} value={e.id}>
                    № {project.experiments.length - i} · {date(e.started_at)}
                  </option>
                ))}
              </select>
            )}
            <a
              className="button"
              href={project.path}
              target="_blank"
              rel="noopener"
            >
              Открыть лендинг ↗
            </a>
          </div>
        </div>
        {error && <p role="alert">{error}</p>}
        {report ? (
          <Results report={report} refresh={() => update((v) => v + 1)} />
        ) : (
          <article className="empty">
            <div>
              <span className="kicker">ПЕРВЫЙ ЭКСПЕРИМЕНТ</span>
              <h1>
                Проверьте новую
                <br />
                версию кнопки
              </h1>
              <p>
                Откройте лендинг и нажмите на значок расширения SplitLab в
                Chrome. Выберите кнопку, настройте вариант B и запустите тест.
              </p>
              <p>
                Первые клики появятся здесь. Для проверки откройте лендинг в
                другом профиле без входа.
              </p>
            </div>
            <div className="graphic">
              <Plot />
            </div>
          </article>
        )}
        {!report && (
          <p className="foot">
            Установка расширения · chrome://extensions → Режим разработчика →
            Загрузить распакованное расширение → dist/extension
          </p>
        )}
      </main>
    </>
  );
}
createRoot(document.getElementById("root")!).render(<Dashboard />);
