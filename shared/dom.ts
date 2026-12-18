export type Change = { text: string } | { color: string };
export function supported(
  el: Element | null,
): el is HTMLButtonElement | HTMLAnchorElement {
  return (
    !!el &&
    el.matches("button,a") &&
    !el.childElementCount &&
    !!el.textContent?.trim()
  );
}
export function apply(el: HTMLElement, change: Change) {
  if ("text" in change) el.textContent = change.text;
  else el.style.setProperty("background-color", change.color, "important");
}
export function snapshot(el: HTMLElement) {
  const text = el.textContent,
    style = el.getAttribute("style");
  return () => {
    el.textContent = text;
    if (style === null) el.removeAttribute("style");
    else el.setAttribute("style", style);
  };
}
export const servers = ["http://localhost:8765", "https://localhost:8443"];
export function integration(script: HTMLScriptElement | null) {
  if (!script?.src) return null;
  const server = new URL(script.src).origin;
  if (!servers.includes(server)) return null;
  const explicit = script.dataset.project;
  if (explicit) return { server, project: explicit };
  if (location.origin !== server) return null;
  const match = location.pathname.match(
    /^\/examples\/(shop|coffee)\/([a-f0-9]{32})\/$/,
  );
  if (match) return { server, project: match[2] };
  const seed =
    location.pathname === "/landing/"
      ? "demo"
      : location.pathname === "/control/"
        ? "second"
        : null;
  return seed
    ? { server, project: seed + "-" + servers.indexOf(server) }
    : null;
}
