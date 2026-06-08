"use strict";

// Same-origin behind Traefik: /api -> FastAPI, /mock -> mock third-party email API.
const API = "/api";
const MOCK = "/mock";

const $ = (id) => document.getElementById(id);
const state = { captchaId: null, access: null, refresh: null, email: null, expiresAt: null };

// ── activity log (structured + collapsible) ───────────────────────────────────
function statusClass(s) {
  if (!s) return "s0";
  return "s" + String(s)[0];
}

function logEntry(method, path, status, body, instance) {
  const empty = $("log").querySelector(".log-empty");
  if (empty) empty.remove();

  const entry = document.createElement("div");
  entry.className = "entry";

  const head = document.createElement("div");
  head.className = "entry-head";
  head.innerHTML =
    `<span class="pill ${statusClass(status)}">${status || "ERR"}</span>` +
    `<span class="method">${method}</span>` +
    `<span class="path"></span>` +
    (instance ? `<span class="served" title="served by API instance"></span>` : "") +
    `<span class="time">${new Date().toLocaleTimeString()}</span>` +
    `<span class="chev">▸</span>`;
  head.querySelector(".path").textContent = path; // textContent avoids HTML injection
  if (instance) head.querySelector(".served").textContent = "⚙ " + instance.slice(0, 12);

  const pre = document.createElement("pre");
  pre.className = "entry-body";
  pre.textContent = typeof body === "string" ? body : JSON.stringify(body, null, 2);

  head.onclick = () => entry.classList.toggle("open");
  entry.append(head, pre);
  $("log").prepend(entry);
}

async function call(method, path, { body, basic, bearer } = {}) {
  const headers = {};
  if (body) headers["Content-Type"] = "application/json";
  if (basic) headers["Authorization"] = "Basic " + btoa(basic);
  if (bearer) headers["Authorization"] = "Bearer " + bearer;
  const res = await fetch(path, { method, headers, body: body ? JSON.stringify(body) : undefined });
  // Read the body exactly once — calling res.json() then res.text() throws on a 204
  // ("body already read"), which previously made logout error out silently.
  const text = await res.text();
  let data;
  try {
    data = text ? JSON.parse(text) : "(no content)";
  } catch {
    data = text;
  }
  return { status: res.status, data, instance: res.headers.get("x-served-by") };
}

// Call + log in one step (the log label drops any query string). Exposed on window so
// the OPAQUE module (opaque.js) logs through the same activity feed.
async function api(method, path, opts = {}) {
  const result = await call(method, path, opts);
  logEntry(method, path.replace(/\?.*/, ""), result.status, result.data, result.instance);
  return result;
}
window.api = api;
window.logEntry = logEntry;

// ── credential mode (password vs OPAQUE) ───────────────────────────────────────
const isOpaque = () => document.querySelector('input[name="authmode"]:checked')?.value === "opaque";

function applyMode() {
  $("mode-note").textContent = isOpaque()
    ? "Password is proven in your browser and never sent to the server."
    : "Password + 4-digit code (Basic Auth), per the spec.";
}

async function initMode() {
  try {
    const { status, data } = await call("GET", `${API}/auth/mode`);
    if (status === 200 && data.default) {
      const radio = document.querySelector(`input[name="authmode"][value="${data.default}"]`);
      if (radio) radio.checked = true;
    }
  } catch {
    /* keep the default (password) */
  }
  applyMode();
}

// ── session state (always visible at the top) ─────────────────────────────────
function renderSession() {
  const bar = $("session-bar");
  if (state.access) {
    bar.classList.add("signed-in");
    bar.classList.remove("signed-out");
    const left = state.expiresAt ? Math.max(0, Math.round((state.expiresAt - Date.now()) / 1000)) : null;
    $("session-text").innerHTML =
      `Signed in as <b>${state.email || "?"}</b>` +
      (left != null ? ` <span class="sub">· access token expires in ${left}s</span>` : "");
  } else {
    bar.classList.add("signed-out");
    bar.classList.remove("signed-in");
    $("session-text").textContent = "Not signed in";
  }
}

function setSession(tokens, email) {
  state.access = tokens.access_token;
  state.refresh = tokens.refresh_token;
  if (email) state.email = email;
  state.expiresAt = Date.now() + (tokens.expires_in || 0) * 1000;
  renderSession();
}

function clearSession() {
  state.access = state.refresh = state.email = state.expiresAt = null;
  renderSession();
}

// ── captcha ───────────────────────────────────────────────────────────────────
async function loadCaptcha() {
  const { status, data } = await call("GET", `${API}/captcha`);
  if (status === 200) {
    state.captchaId = data.challenge_id;
    $("captcha-img").src = data.image;
  } else {
    logEntry("GET", "/api/captcha", status, data);
  }
}

// ── sign up → activate → log in ───────────────────────────────────────────────
async function register() {
  const email = $("su-email").value.trim();
  const confirm = $("su-email2").value.trim();
  const password = $("su-password").value;

  if (email !== confirm) {
    $("su-email2").classList.add("bad");
    logEntry("POST", "/api/register", 0, "The two email fields do not match.");
    return;
  }
  $("su-email2").classList.remove("bad");

  // The captcha guards registration in BOTH modes.
  const captchaId = state.captchaId;
  const captchaAnswer = $("captcha-answer").value.trim();
  let ok;
  if (isOpaque()) {
    if (!window.opaqueFlow) return logEntry("POST", "/api/opaque/register/start", 0, "OPAQUE client still loading…");
    ok = (await window.opaqueFlow.register(email, password, captchaId, captchaAnswer)).status === 204;
  } else {
    const { status } = await api("POST", `${API}/register`, {
      body: { email, password, captcha_id: captchaId, captcha_answer: captchaAnswer },
    });
    ok = status === 202;
  }
  loadCaptcha(); // a captcha is one-shot — refresh it in both modes
  $("captcha-answer").value = "";
  if (ok) {
    $("li-email").value = email; // pre-fill login with the account just created
    setTimeout(() => checkInbox(email), 400);
  }
}

async function checkInbox(email) {
  email = (typeof email === "string" && email) || $("su-email").value.trim();
  const { status, data } = await call("GET", `${MOCK}/inbox?to=${encodeURIComponent(email)}&limit=1`);
  const box = $("inbox");
  if (status === 200 && data.emails && data.emails.length) {
    const latest = data.emails[0];
    box.classList.remove("muted");
    box.innerHTML = `Code for <b></b>: <span class="code" title="click to use"></span>`;
    box.querySelector("b").textContent = email;
    const codeEl = box.querySelector(".code");
    codeEl.textContent = latest.code;
    codeEl.onclick = () => ($("code").value = latest.code);
  } else {
    box.classList.add("muted");
    box.textContent = "No email yet — click again in a moment.";
  }
}

async function activate() {
  const email = $("su-email").value.trim();
  const code = $("code").value.trim();
  let res;
  if (isOpaque()) {
    if (!window.opaqueFlow) return logEntry("POST", "/api/opaque/activate", 0, "OPAQUE client still loading…");
    res = await window.opaqueFlow.activate(email, code);
  } else {
    res = await api("POST", `${API}/activate`, { body: { code }, basic: `${email}:${$("su-password").value}` });
  }
  if (res.status === 200) setSession(res.data, email);
}

async function login() {
  const email = $("li-email").value.trim();
  const password = $("li-password").value;
  let res;
  if (isOpaque()) {
    if (!window.opaqueFlow) return logEntry("POST", "/api/opaque/login/start", 0, "OPAQUE client still loading…");
    res = await window.opaqueFlow.login(email, password);
  } else {
    res = await api("POST", `${API}/auth/login`, { body: { email, password } });
  }
  if (res.status === 200) setSession(res.data, email);
}

// ── session actions ───────────────────────────────────────────────────────────
async function me() {
  // Always call the server with whatever token we hold. After logout there is none,
  // so the server replies 401 — which is exactly how you see that you are logged out.
  await api("GET", `${API}/me`, state.access ? { bearer: state.access } : {});
}

async function refresh() {
  if (!state.refresh) {
    logEntry("POST", "/api/auth/refresh", 0, "Not signed in — nothing to refresh.");
    return;
  }
  const { status, data } = await api("POST", `${API}/auth/refresh`, { body: { refresh_token: state.refresh } });
  if (status === 200) setSession(data); // keep the same email
}

async function logout() {
  if (!state.refresh) {
    logEntry("POST", "/api/auth/logout", 0, "Not signed in.");
    return;
  }
  const revoked = state.access; // keep a copy to prove the token is dead afterwards
  try {
    // Send the access token (Bearer) so the server revokes it + the refresh token (body).
    await api("POST", `${API}/auth/logout`, {
      body: { refresh_token: state.refresh },
      bearer: state.access,
    });
    // Prove it worked: reusing the very same access token is now rejected (401),
    // because the server revoked it — not just because the browser forgot it.
    if (revoked) await api("GET", `${API}/me`, { bearer: revoked });
  } finally {
    clearSession(); // always clear locally, even if a call errors
  }
}

// ── scalability showcase ──────────────────────────────────────────────────────
async function checkBalance() {
  const box = $("balance");
  box.classList.remove("muted");
  box.textContent = "Sending 20 concurrent requests…";
  const total = 20;
  const instances = await Promise.all(
    Array.from({ length: total }, () =>
      call("GET", `${API}/health/ready`).then((r) => r.instance || "?"),
    ),
  );
  const counts = {};
  for (const inst of instances) counts[inst.slice(0, 12)] = (counts[inst.slice(0, 12)] || 0) + 1;
  const summary = Object.entries(counts)
    .sort((a, b) => b[1] - a[1])
    .map(([inst, n]) => `${inst} ×${n}`)
    .join("  ·  ");
  box.textContent = `${total} requests → ${Object.keys(counts).length} API instance(s):  ${summary}`;
  logEntry("GET", `/api/health/ready ×${total}`, 200, counts);
}

// ── wiring ───────────────────────────────────────────────────────────────────
$("captcha-refresh").onclick = () => loadCaptcha();
$("btn-balance").onclick = () => checkBalance();
$("btn-register").onclick = () => register();
$("btn-inbox").onclick = () => checkInbox();
$("btn-activate").onclick = () => activate();
$("btn-login").onclick = () => login();
$("btn-me").onclick = () => me();
$("btn-refresh").onclick = () => refresh();
$("btn-logout").onclick = () => logout();
$("btn-clear").onclick = () => ($("log").innerHTML = "");
$("autoexpand").onchange = (e) => $("log").classList.toggle("expanded", e.target.checked);
document.querySelectorAll('input[name="authmode"]').forEach((r) => (r.onchange = applyMode));

renderSession();
initMode();
loadCaptcha();
setInterval(() => {
  if (state.access) renderSession();
}, 1000);
