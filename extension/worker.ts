async function openEditor(tab: chrome.tabs.Tab) {
  if (!tab.id || !tab.url) return;
  const page = new URL(tab.url);
  if (
    !["https://localhost:8443", "http://localhost:8765"].includes(
      page.origin,
    ) ||
    !["/landing/", "/control/"].includes(page.pathname)
  ) {
    await chrome.tabs.create({ url: "http://localhost:8765/" });
    return;
  }
  await chrome.scripting.executeScript({
    target: { tabId: tab.id },
    files: ["editor.js"],
  });
}
chrome.action.onClicked.addListener(openEditor);
