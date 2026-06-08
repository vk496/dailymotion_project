"use strict";

// Populate "explore the stack" from GET /api/dev/services (dev-only). Each admin UI
// runs on its own host port; we build links from the current hostname + that port so
// you never have to look up ports or passwords in .env.
function urlFor(s) {
  if (s.same_origin) return s.path || "/";
  if (!s.port) return null; // random/unset port → not directly linkable
  return `${location.protocol}//${location.hostname}:${s.port}${s.path || ""}${s.query || ""}`;
}

async function loadServices() {
  const ul = document.getElementById("tools");
  let services;
  try {
    const res = await fetch("/api/dev/services");
    if (!res.ok) throw new Error(res.status);
    services = await res.json();
  } catch {
    ul.innerHTML = '<li class="muted">Service directory unavailable (dev only).</li>';
    return;
  }

  ul.innerHTML = "";
  for (const s of services) {
    const li = document.createElement("li");
    const url = urlFor(s);

    if (url) {
      const a = document.createElement("a");
      a.href = url;
      a.target = "_blank";
      a.rel = "noopener";
      a.textContent = s.name;
      li.append(a);
    } else {
      const span = document.createElement("span");
      span.className = "tool-name";
      span.textContent = s.name;
      li.append(span);
    }

    const note = document.createElement("span");
    note.textContent = url ? s.note : s.note + " · set its *_PORT in .env to open it here";
    li.append(note);

    if (s.username) {
      const creds = document.createElement("span");
      creds.className = "creds";
      creds.textContent = `login: ${s.username} / ${s.password}`;
      li.append(creds);
    }
    ul.append(li);
  }
}

loadServices();
