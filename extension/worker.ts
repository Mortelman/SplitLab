import { servers } from "../shared/dom";
import type { Project } from "../shared/api";

chrome.action.onClicked.addListener(async (tab) => {
  if (!tab.id || !tab.url) return;
  const page = new URL(tab.url);
  if (
    !["https:", "http:"].includes(page.protocol) ||
    (servers.includes(page.origin) && page.pathname === "/")
  ) {
    await chrome.tabs.create({ url: servers[0] + "/" });
    return;
  }
  await chrome.scripting.executeScript({
    target: { tabId: tab.id },
    files: ["editor.js"],
  });
});

// Author cookies stay on SplitLab. Only the isolated editor can request these two operations.
chrome.runtime.onMessage.addListener((message, sender, reply) => {
  if (
    sender.id !== chrome.runtime.id ||
    !sender.url ||
    sender.frameId !== 0 ||
    !servers.includes(message.server)
  )
    return;
  const page = new URL(sender.url);
  async function call(path: string, body?: unknown) {
    const res = await fetch(message.server + "/api/" + path, {
      credentials: "include",
      method: body ? "POST" : "GET",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
      signal: AbortSignal.timeout(6000),
      redirect: "error",
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || "Ошибка сервера");
    return data;
  }
  async function handle() {
    const list: Project[] = await call("projects");
    const project = list.find(
      (p) =>
        p.id === message.project &&
        !p.archived &&
        p.origin === page.origin &&
        p.path === page.pathname,
    );
    if (!project)
      throw new Error(
        "Проверьте адрес страницы и войдите под владельцем проекта.",
      );
    const active = list
      .flatMap((p) => p.experiments)
      .find((e) => !e.stopped_at);
    if (active)
      return {
        id: active.id,
        other: !project.experiments.some((e) => e.id === active.id),
      };
    if (!message.draft)
      return { name: project.name, template: project.template };
    const draft = await call(
      "projects/" + project.id + "/experiments",
      message.draft,
    );
    return call("experiments/" + draft.id + "/start", {});
  }
  handle()
    .then(reply)
    .catch((e) => reply({ error: e.message }));
  return true;
});
