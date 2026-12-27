"use strict";
const $ = (id) => document.getElementById(id);
let token = "";
try { token = sessionStorage.getItem("tv-utils-token") || ""; } catch (_) {}
let connected = false;
let busy = false;
let polling = false;
let appSignature = "";
const notice = (text, error = false) => {
  $("notice").textContent = text;
  $("notice").classList.toggle("error", error);
};
function controls() {
  $("remote-keys").disabled = !connected || busy;
  $("text-controls").disabled = !connected || busy;
  $("disconnect").disabled = !connected || busy;
  $("connect").disabled = busy;
  $("discover").disabled = busy;
  $("lock").disabled = busy;
  document.querySelectorAll("[data-app]").forEach((b) => { b.disabled = !connected || busy; });
}
function lockPage() {
  token = "";
  connected = false;
  try { sessionStorage.removeItem("tv-utils-token"); } catch (_) {}
  $("workspace").hidden = true;
  $("unlock-panel").hidden = false;
  $("badge").textContent = "Locked";
  $("badge").classList.remove("connected");
  controls();
}
async function api(path, body) {
  const abort = new AbortController();
  const timeout = setTimeout(() => abort.abort(), path === "connect" ? 75000 : 12000);
  try {
    const response = await fetch(`/api/${path}`, {
      method: body === undefined ? "GET" : "POST",
      headers: { Authorization: `Bearer ${token}`, "Content-Type": "application/json" },
      body: body === undefined ? undefined : JSON.stringify(body),
      signal: abort.signal, cache: "no-store",
    });
    const data = await response.json();
    if (response.status === 401) lockPage();
    if (!response.ok) throw new Error(typeof data.detail === "string" ? data.detail : "Check the IP address and input fields.");
    return data;
  } catch (e) {
    if (e.name === "AbortError") throw new Error("Request timed out. Check the TV and laptop, then reconnect.");
    if (e instanceof TypeError) throw new Error("Cannot reach the laptop bridge. Keep it running and awake, then retry.");
    throw e;
  } finally { clearTimeout(timeout); }
}
function render(state) {
  connected = state.connected;
  $("badge").textContent = connected ? "Connected" : state.phase === "connecting" ? "Pairing…" : "Disconnected";
  $("badge").classList.toggle("connected", connected);
  $("target-label").textContent = state.host || "Choose a TV";
  const apps = state.apps || [];
  const current = apps.find((a) => a.id === state.current_app);
  $("now-playing").textContent = connected ? `Foreground · ${current?.title || state.current_app || "TV home"}` : "No TV connected";
  $("volume-label").textContent = connected ? `Volume ${state.volume ?? "—"}${state.muted ? " · muted" : ""}` : "Volume —";
  const signature = JSON.stringify([connected, state.apps_unavailable, apps]);
  if (signature !== appSignature) {
    appSignature = signature;
    $("apps").replaceChildren();
    if (!apps.length) {
      const p = document.createElement("p"); p.className = "hint";
      if (!connected) p.textContent = "Connect to load your installed apps.";
      else if (state.apps_unavailable) p.textContent = "App list unavailable. Remote buttons still work. Reconnect to retry.";
      else p.textContent = "No launchable apps reported.";
      $("apps").append(p);
    }
    apps.forEach((a) => {
      const button = document.createElement("button"); button.type = "button";
      button.textContent = a.title; button.dataset.app = a.id;
      button.addEventListener("click", () => action("launch", {app_id:a.id}, `Launch sent · ${a.title}`));
      $("apps").append(button);
    });
  }
  document.querySelectorAll("[data-app]").forEach((b) => {
    b.classList.toggle("active", b.dataset.app === state.current_app);
    b.setAttribute("aria-pressed", String(b.dataset.app === state.current_app));
  });
  controls();
}
async function refresh() {
  if (!token || polling || document.hidden) return;
  const currentToken = token;
  polling = true;
  try { const state = await api("status"); if (token === currentToken) render(state); }
  catch (e) { connected = false; controls(); $("badge").textContent = token ? "Bridge offline" : "Locked"; $("badge").classList.remove("connected"); notice(e.message, true); }
  finally { polling = false; }
}
async function action(path, body, message) {
  if (busy) return;
  busy = true; controls();
  try { await api(path, body); notice(message); await refresh(); }
  catch (e) { notice(e.message, true); }
  finally { busy = false; controls(); }
}
$("unlock-form").addEventListener("submit", async (event) => {
  event.preventDefault(); token = $("access-code").value.trim();
  try {
    const state = await api("status");
    try { sessionStorage.setItem("tv-utils-token", token); } catch (_) {}
    $("access-code").value = ""; $("unlock-panel").hidden = true; $("workspace").hidden = false;
    render(state); notice("Controller ready. Choose your TV or use Find TVs.");
  } catch (e) { notice(e.message, true); }
});
$("lock").addEventListener("click", () => { lockPage(); notice("Page locked. The laptop's TV connection is unchanged."); });
$("discover").addEventListener("click", async () => {
  if (busy) return;
  busy = true; controls(); notice("Looking for TVs on the laptop's network…");
  try {
    const result = await api("discover", {});
    $("discovered").replaceChildren(...result.hosts.map((host) => { const option = document.createElement("option"); option.value = host; return option; }));
    if (result.hosts.length === 1) $("tv-host").value = result.hosts[0];
    $("discovery-result").textContent = result.hosts.length ? `Found: ${result.hosts.join(", ")}` : "No TVs found. Enter the IP manually; extenders can limit discovery.";
    notice("Discovery complete. Select an address and connect.");
  } catch (e) { notice(e.message, true); }
  finally { busy = false; controls(); }
});
$("connect-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  if (busy) return;
  busy = true; connected = false; controls();
  $("badge").textContent = "Pairing…";
  notice("Connecting… approve the prompt on your TV if shown. Allow up to a minute.");
  try {
    const state = await api("connect", {host:$("tv-host").value.trim(), plain_ws:$("plain-ws").checked});
    render(state); $("connection-panel").open = false;
    notice("Connected. Remote buttons are ready.");
  } catch (e) { await refresh(); notice(e.message, true); }
  finally { busy = false; controls(); }
});
$("disconnect").addEventListener("click", () => action("disconnect", {}, "Disconnected. The saved TV pairing is retained."));
document.querySelectorAll("[data-key]").forEach((button) => button.addEventListener("click", () => action("key", {button:button.dataset.key}, `Sent · ${button.dataset.key}`)));
$("text-form").addEventListener("submit", (event) => { event.preventDefault(); action("text", {text:$("tv-text").value, replace:$("replace").checked}, "Text sent. Check the focused field on your TV."); });
document.addEventListener("keydown", (event) => {
  if (!connected || busy || event.repeat || event.metaKey || event.ctrlKey || event.altKey || event.shiftKey) return;
  if (event.target.closest("input, textarea, select, button, summary, [contenteditable]")) return;
  const key = {ArrowUp:"UP", ArrowDown:"DOWN", ArrowLeft:"LEFT", ArrowRight:"RIGHT", Enter:"ENTER", Escape:"BACK"}[event.key];
  if (key) { event.preventDefault(); action("key", {button:key}, `Sent · ${key}`); }
});
document.addEventListener("visibilitychange", refresh);
setInterval(refresh, 2500);
if (token) {
  api("status").then((state) => {
    $("unlock-panel").hidden = true; $("workspace").hidden = false; render(state);
    notice(state.connected ? "Controller connected." : "Controller ready. Choose your TV.");
  }).catch((e) => { lockPage(); notice(e.message, true); });
}
