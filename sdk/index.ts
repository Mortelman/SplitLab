import { apply, integration, supported, type Change } from "../shared/dom";
const site = integration(document.currentScript as HTMLScriptElement | null);
const page = { project: site?.project, path: location.pathname };
const prefix = "splitlab:event:" + site?.project + ":";
type Entry = {
  event_id: string;
  experiment_id: string;
  visitor_id: string;
  variant: "A" | "B";
  type: "click" | "join";
  occurred_at: string;
};
type Config = Pick<Entry, "experiment_id" | "variant"> & {
  selector: string;
  change: Change;
  joined_at: string | null;
};

function send(path: string, body: unknown) {
  return fetch(site!.server + "/sdk/" + path, {
    credentials: "same-origin",
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
    keepalive: true,
    referrerPolicy: "no-referrer",
    signal: AbortSignal.timeout(2000),
  });
}
function diagnostic(issue: string, experiment_id?: string) {
  void send("diagnostics", { ...page, issue, experiment_id }).catch(() => {});
}
async function deliver(entry: Entry) {
  const key = prefix + entry.event_id;
  if (Date.now() - Date.parse(entry.occurred_at) < 35 * 60000) {
    try {
      const r = await send("events", entry);
      if (r.status >= 500 || r.status === 429) throw new Error();
    } catch {
      setTimeout(() => void deliver(entry), 5000);
      return;
    }
  }
  try {
    localStorage.removeItem(key);
  } catch {}
}
async function run() {
  diagnostic("connected");
  const key = "splitlab:visitor";
  if (!localStorage.getItem(key))
    localStorage.setItem(key, crypto.randomUUID());
  const visitor_id = localStorage.getItem(key);
  if (!visitor_id) return;
  for (const name of Object.keys(localStorage).filter((k) =>
    k.startsWith(prefix),
  )) {
    try {
      const entry = JSON.parse(localStorage.getItem(name)!);
      if (entry.visitor_id === visitor_id) void deliver(entry);
    } catch {}
  }
  const res = await send("config", { ...page, visitor_id });
  if (!res.ok) return;
  const config: Config | null = await res.json();
  if (!config) return;
  const { experiment_id, selector, change, variant, joined_at } = config;
  const elements = document.querySelectorAll(selector);
  const el = elements[0];
  if (elements.length !== 1 || !supported(el)) {
    diagnostic(elements.length > 1 ? "ambiguous" : "missing", experiment_id);
    return;
  }
  if (variant === "B") apply(el, change);
  const start = joined_at ? Date.parse(joined_at) : Date.now();
  function emit(type: Entry["type"]) {
    const event: Entry = {
      type,
      event_id: crypto.randomUUID(),
      experiment_id,
      variant,
      visitor_id: visitor_id!,
      occurred_at: new Date().toISOString(),
    };
    try {
      localStorage.setItem(prefix + event.event_id, JSON.stringify(event));
    } catch {}
    void deliver(event);
  }
  if (!joined_at) emit("join");
  el.addEventListener(
    "click",
    () => {
      if (Date.now() - start <= 30 * 60000) emit("click");
    },
    { once: true, passive: true, capture: true },
  );
}
if (site) void run().catch(() => {});
