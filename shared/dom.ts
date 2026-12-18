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
export function projectId() {
  return (
    (location.pathname === "/landing/" ? "demo" : "second") +
    "-" +
    (location.protocol === "https:" ? 1 : 0)
  );
}
