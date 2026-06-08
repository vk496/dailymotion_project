// OPAQUE client flow. The password is turned into proof here, in the browser, via the
// same WASM client (opaquewasm) the opaquepy server is wire-compatible with — the server
// only ever sees opaque blobs. Exposes window.opaqueFlow; app.js calls it when the
// "OPAQUE" credential mode is selected, and logs go through the shared window.api().
import init, {
  client_register_wasm,
  client_register_finish_wasm,
  client_login_wasm,
  client_login_finish_wasm,
} from "/vendor/opaquewasm/opaquewasm.js";

const OP = "/api/opaque";
const ready = init(); // fetches opaquewasm_bg.wasm next to this module

// Register (2 round-trips): the server checks the captcha + stores only an OPAQUE
// record, then emails the code. The password is turned into proof here, never sent.
async function register(email, password, captchaId, captchaAnswer) {
  await ready;
  const state = client_register_wasm(password);
  const start = await window.api("POST", `${OP}/register/start`, {
    body: { email, request: state.message, captcha_id: captchaId, captcha_answer: captchaAnswer },
  });
  if (start.status !== 200) return start;
  const record = client_register_finish_wasm(state, password, start.data.message);
  return window.api("POST", `${OP}/register/finish`, { body: { email, record } });
}

// Activate with the emailed 4-digit code (code possession proves email ownership).
async function activate(email, code) {
  await ready;
  return window.api("POST", `${OP}/activate`, { body: { email, code } });
}

// Login (2 round-trips). A wrong password fails here in the browser — the server never learns it.
async function login(email, password) {
  await ready;
  const state = client_login_wasm(password);
  const start = await window.api("POST", `${OP}/login/start`, { body: { email, request: state.message } });
  if (start.status !== 200) return start;
  let proof;
  try {
    proof = client_login_finish_wasm(state, password, start.data.message);
  } catch {
    window.logEntry?.("POST", `${OP}/login/finish`, 0, "Wrong password — rejected in your browser; the server never learns it.");
    return { status: 0, data: null };
  }
  return window.api("POST", `${OP}/login/finish`, { body: { login_id: start.data.login_id, finish: proof.message } });
}

window.opaqueFlow = { register, activate, login };
