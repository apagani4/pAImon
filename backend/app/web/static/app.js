"use strict";

// BEGIN SAFE MARKDOWN — solo nodos DOM permitidos, ningún intérprete HTML o URL.
function appendInline(parent, text, depth = 0) {
  if (depth >= 3) { parent.append(document.createTextNode(text)); return; }
  const pattern = /(`[^`\n]+`|\*\*[^*\n]+\*\*|__[^_\n]+__|\*[^*\n]+\*|_[^_\n]+_)/g;
  let start = 0;
  for (const match of text.matchAll(pattern)) {
    parent.append(document.createTextNode(text.slice(start, match.index)));
    const token = match[0], code = token.startsWith("`"), strong = token.startsWith("**") || token.startsWith("__");
    const node = document.createElement(code ? "code" : strong ? "strong" : "em");
    const body = token.slice(strong ? 2 : 1, strong ? -2 : -1);
    if (code) node.textContent = body;
    else appendInline(node, body, depth + 1);
    parent.append(node);
    start = match.index + token.length;
  }
  parent.append(document.createTextNode(text.slice(start)));
}
function renderSafeMarkdown(text) {
  const root = document.createElement("div");
  root.className = "answer-content";
  const lines = String(text).replace(/\r\n?/g, "\n").split("\n");
  let paragraph = [], list = null;
  function flush() {
    if (paragraph.length) {
      const p = document.createElement("p");
      appendInline(p, paragraph.join("\n")); root.append(p); paragraph = [];
    }
  }
  for (let i = 0; i < lines.length; i++) {
    const line = lines[i], fence = line.match(/^ {0,3}(`{3,}|~{3,})(.*)$/);
    if (fence) {
      flush(); list = null;
      const body = [], marker = fence[1];
      for (i++; i < lines.length; i++) {
        const closing = lines[i].match(/^ {0,3}(`{3,}|~{3,})\s*$/);
        if (closing && closing[1][0] === marker[0] && closing[1].length >= marker.length) break;
        body.push(lines[i]);
      }
      const pre = document.createElement("pre"), code = document.createElement("code");
      code.textContent = body.join("\n"); pre.append(code); root.append(pre); continue;
    }
    const heading = line.match(/^ {0,3}(#{1,6})\s+(.+?)\s*#*$/);
    const item = line.match(/^\s*(?:([-+*])|([0-9]{1,6})[.)])\s+(.+)$/);
    if (heading) {
      flush(); list = null;
      const h = document.createElement("h" + Math.min(6, heading[1].length + 2));
      appendInline(h, heading[2]); root.append(h);
    } else if (item) {
      flush(); const tag = item[2] ? "ol" : "ul";
      if (!list || list.tagName.toLowerCase() !== tag) {
        list = document.createElement(tag);
        if (item[2]) list.setAttribute("start", String(Number(item[2])));
        root.append(list);
      }
      const li = document.createElement("li"); appendInline(li, item[3]); list.append(li);
    } else {
      list = null;
      if (!line.trim()) flush(); else paragraph.push(line);
    }
  }
  flush(); return root;
}
// END SAFE MARKDOWN


const byId = (id) => document.getElementById(id);
const loginPanel = byId("login-panel"), workspace = byId("workspace");
const messages = byId("messages"), welcome = messages.firstElementChild.cloneNode(true);
let selectedModel = null, sessionUser = null, settingsActive = false, chatScroll = 0;
let csrf = null, authenticated = false, pending = false, controller = null, expiryTimer = null;

function notice(element, text) {
  element.textContent = text;
  element.hidden = !text;
}
function lock(message = "") {
  authenticated = false;
  selectedModel = null; sessionUser = null; settingsActive = false;
  byId("chat-title").textContent = "Seguretat Informàtica";
  byId("model-toggle").textContent = "Auto ▾"; closeModels(false);
  byId("settings-view").hidden = true; byId("chat-content").hidden = false;
  byId("scope-control").hidden = false; byId("model-control").hidden = false;
  byId("settings-account").textContent = ""; byId("settings-models").textContent = "";
  csrf = null;
  clearTimeout(expiryTimer);
  if (controller) controller.abort();
  loginPanel.hidden = false;
  workspace.hidden = true;
  byId("logout").hidden = true;
  byId("user-name").textContent = "";
  byId("details-panel").hidden = true;
  closeProfile(false);
  messages.replaceChildren(welcome.cloneNode(true));
  byId("question").value = "";
  byId("question").style.height = "auto";
  byId("counter").textContent = "0 / 2000";
  byId("password").value = "";
  byId("account-password").value = "";
  byId("register-password").value = "";
  byId("register-confirmation").value = "";
  byId("details-content").replaceChildren();
  notice(byId("login-error"), message);
}
function unlock(data) {
  sessionUser = data.user || {username:"Operador de demo",role:"demo"};
  csrf = data.csrf_token;
  authenticated = true;
  loginPanel.hidden = true;
  workspace.hidden = false;
  byId("logout").hidden = false;
  byId("user-name").textContent = data.user ? data.user.username : "Operador de demo";
  byId("details-panel").hidden = true;
  clearTimeout(expiryTimer);
  expiryTimer = setTimeout(() => lock("La sessió ha caducat. Torna a entrar per continuar."), data.expires_in * 1000);
  byId("question").focus();
}
function setPending(value) {
  pending = value;
  byId("send").disabled = value;
  byId("new-chat").disabled = value;
  byId("model-toggle").disabled = value;
  byId("question").disabled = value;
  byId("ra").disabled = value;

  byId("busy").hidden = !value;
}
async function post(path, data, signal) {
  const headers = {"Content-Type": "application/json"};
  if (csrf) headers["X-CSRF-Token"] = csrf;
  const response = await fetch(path, {method: "POST", headers, credentials: "same-origin",
    cache: "no-store", redirect: "error", body: JSON.stringify(data), signal});
  let result;
  try { result = await response.json(); } catch { throw new Error("connection"); }
  if (!response.ok) {
    const error = new Error("request");
    error.status = response.status;
    error.code = result.error_code;
    throw error;
  }
  return result;
}
function errorMessage(error) {
  if (error.status === 401) return "La sessió ha caducat. Torna a entrar per continuar.";
  if (error.status === 403) return "No hem pogut validar la sessió. Torna a entrar.";
  if (error.status === 422) return "Revisa la pregunta, el RA i el model seleccionat. Si el model ja no està disponible, tria Auto.";
  if (error.status === 429) return "El tutor està ocupat. Espera uns segons i torna-ho a provar.";
  if (error.status === 504 || error.name === "AbortError") return "La resposta està trigant massa. Torna-ho a provar d'aquí a uns instants.";
  return "Ara mateix no podem connectar amb el tutor. L'operador pot comprovar la connexió privada.";
}
function nearLatest() {
  return messages.scrollHeight - messages.clientHeight - messages.scrollTop < 100;
}
function scrollLatest(allowed) { if (allowed) messages.scrollTop = messages.scrollHeight; }
function addMessage(role, text, label) {
  const follow = role === "student" || nearLatest();
  const article = document.createElement("article");
  article.className = "message " + role;
  const bubble = document.createElement("div");
  bubble.className = "bubble";
  const title = document.createElement("span");
  title.className = "message-label";
  title.textContent = label;
  const paragraph = document.createElement("p");
  paragraph.textContent = text;
  bubble.append(title, paragraph);
  article.append(bubble);
  messages.append(article);
  scrollLatest(follow);
  return bubble;
}
function renderAnswer(data) {
  const follow = nearLatest();
  const refs = Array.isArray(data.cited_references) ? data.cited_references : [];
  const labels = new Map(refs.map((ref, i) => [ref.citation_id, "[font " + (i + 1) + "]"]));
  const text = data.status === "NO_CONTEXT"
    ? "No he trobat prou context als apunts d'aquest RA per respondre amb fonts. Prova una pregunta més concreta o revisa el RA seleccionat."
    : String(data.text || "No s'ha pogut preparar una resposta.")
      .replace(/\[?src-[\w-]+\]?/g, (id) => labels.get(id.replace(/^\[|\]$/g, "")) || "[referència no verificada]")
      .replace(/\b[a-f0-9]{64}\b/gi, "[identificador]");
  const bubble = addMessage("tutor", text, "pAImon · " + data.ra + " · " + (data.language === "ca" ? "Català" : "Castellano"));
  const plain = bubble.querySelector("p");
  plain.replaceWith(renderSafeMarkdown(text));
  if (data.text) {
    const copy = document.createElement("button");
    copy.type = "button"; copy.className = "button copy-answer";
    copy.textContent = "Copiar resposta";
    copy.setAttribute("aria-label", "Copiar el text de la resposta");
    copy.addEventListener("click", async () => {
      try { await navigator.clipboard.writeText(String(data.text)); copy.textContent = "Copiada"; }
      catch { copy.textContent = "Selecciona el text per copiar-lo"; }
    });
    bubble.append(copy);
  }
  if (refs.length) {
    const section = document.createElement("section");
    section.className = "citations";
    const heading = document.createElement("h3");
    heading.textContent = "FONTS CITADES · " + refs.length;
    section.append(heading);
    refs.forEach((ref, i) => {
      const card = document.createElement("div");
      card.className = "source";
      const name = document.createElement("strong");
      const filename = String(ref.relative_path).split("/").pop().replace(/\.md$/i, "");
      name.textContent = "[font " + (i + 1) + "] " + filename;
      const originalTitle = document.createElement("span");
      originalTitle.className = "source-title";
      originalTitle.textContent = "Títol original: " + ref.document_title;
      const path = document.createElement("span");
      path.className = "path";
      path.textContent = ref.learning_outcome_code + " · " + ref.relative_path;
      const details = document.createElement("details"), summary = document.createElement("summary"), code = document.createElement("code");
      summary.textContent = "Identificador de la referència";
      code.textContent = ref.citation_id;
      details.append(summary, code);
      card.append(name, originalTitle, path, details);
      section.append(card);
    });
    bubble.append(section);
  }
  if ((data.warnings || []).length || data.status === "GENERATED_WITH_WARNINGS") {
    const warning = document.createElement("p");
    warning.className = "warning";
    const warnings = data.warnings || [];
    const reasons = [];
    if (warnings.includes("GENERATION_LIMIT_REACHED")) reasons.push("Resposta possiblement incompleta: s'ha assolit el límit de generació. Pots tornar a preguntar explícitament o concretar la pregunta; no es repetirà automàticament.");
    if (warnings.includes("SHORT_RESPONSE_REVIEW")) reasons.push("La resposta és molt breu: comprova si respon tot el que has preguntat.");
    if (warnings.includes("UNEXPECTED_FINISH_REASON")) reasons.push("La generació ha acabat d'una manera inesperada. Pot estar incompleta.");
    if (warnings.some(w => /CITATION/.test(w))) reasons.push("Algunes referències no s'han pogut validar. Contrasta la resposta amb els apunts.");
    warning.textContent = reasons.join(" ") || "Resposta amb advertiments: contrasta-la amb els apunts.";
    bubble.append(warning);
  }
  if (refs.length) {
    const caveat = document.createElement("p");
    caveat.className = "warning";
    caveat.textContent = "Les referències existeixen als apunts; això no garanteix que totes les afirmacions siguin correctes.";
    bubble.append(caveat);
  }
  scrollLatest(follow);
}
byId("login-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const button = byId("login-button");
  button.disabled = true;
  notice(byId("login-error"), "");
  try {
    const result = await post("/demo/login", {password: byId("password").value});
    byId("password").value = "";
    const check = await fetch("/demo/session", {credentials: "same-origin", cache: "no-store", redirect: "error"});
    if (!check.ok) throw new Error("cookie");
    unlock(await check.json());
  } catch (error) {
    byId("password").value = "";
    notice(byId("login-error"), error.status === 401 ? "La contrasenya no és correcta." : error.status === 429
      ? "Massa intents. Espera un minut abans de tornar-ho a provar."
      : error.status === 422 ? "La contrasenya de demostració ha de tenir entre 16 i 256 caràcters."
      : error.message === "cookie" ? "El navegador no ha acceptat la sessió segura. Obre la demo a localhost amb Chrome o Firefox."
      : "No s'ha pogut iniciar la sessió. Comprova l'adreça privada de la demo.");
  } finally { button.disabled = false; }
});
byId("logout").addEventListener("click", async () => {
  if (controller) controller.abort();
  closeProfile(false);
  try {
    await post("/demo/logout", {});
    lock();
  } catch (error) {
    if (error.status === 401) lock();
    else notice(byId("chat-error"), "No hem pogut tancar la sessió al servidor. Torna-ho a provar o atura la demo.");
  }
});
byId("question").addEventListener("input", () => {
  const field = byId("question");
  byId("counter").textContent = field.value.length + " / 2000";
  field.style.height = "auto";
  field.style.height = Math.min(180, field.scrollHeight) + "px";
});
byId("question").addEventListener("keydown", (event) => {
  if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
    event.preventDefault();
    if (!pending) byId("question-form").requestSubmit();
  }
});
byId("question-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  if (pending || !authenticated) return;
  const question = byId("question").value.trim();
  if (!question || question.length > 2000) { notice(byId("chat-error"), "Escriu una pregunta de com a màxim 2.000 caràcters."); return; }
  const ra = byId("ra").value;
  addMessage("student", question, "Tu · " + ra);
  byId("question").value = "";
  byId("question").style.height = "auto";
  byId("counter").textContent = "0 / 2000";
  setPending(true);
  notice(byId("chat-error"), "");
  controller = new AbortController();
  const timer = setTimeout(() => controller && controller.abort(), 620000);
  try {
    const result = await post("/demo/ask", {question, course_code: "IC10", module_code: "0226", ra, ...(selectedModel ? {model:selectedModel} : {})}, controller.signal);
    if (authenticated) renderAnswer(result);
  } catch (error) {
    if (authenticated) {
      if (error.status === 401 || error.status === 403) lock(errorMessage(error));
      else notice(byId("chat-error"), errorMessage(error));
    }
  } finally {
    clearTimeout(timer);
    controller = null;
    setPending(false);
    if (authenticated && !settingsActive) byId("question").focus();
  }
});
(async () => {
  try {
    const response = await fetch("/demo/session", {credentials: "same-origin", cache: "no-store", redirect: "error"});
    if (response.ok) unlock(await response.json());
    else lock();
  } catch { lock("No podem connectar amb la demo. Comprova que el servidor està en marxa."); }
  finally { byId("login-button").disabled = false; }
})();


/* Catàleg ampliable de professors. Només el professor actual té una acció activa. */
const teachers = Object.freeze([
  {id: "ic10-0226", name: "Seguretat Informàtica", icon: "◈", available: true},
  {id: "network-systems", name: "Sistemes Operatius en Xarxa", icon: "⌘", available: false},
  {id: "web-applications", name: "Aplicacions Web", icon: "◇", available: false}
]);
function mobileSidebar() { return typeof matchMedia === "function" && matchMedia("(max-width:650px)").matches; }
function setSidebar(open) {
  workspace.setAttribute("data-sidebar", open ? "open" : "closed");
  byId("sidebar-toggle").setAttribute("aria-expanded", String(open));
  byId("sidebar-toggle").hidden = open;
  byId("sidebar-backdrop").hidden = !open || !mobileSidebar();
  if (!open) closeProfile(false);
}
let sidebarOpen = typeof matchMedia !== "function" || !matchMedia("(max-width:650px)").matches;
setSidebar(sidebarOpen);
byId("sidebar-toggle").addEventListener("click", () => {
  sidebarOpen = !sidebarOpen; setSidebar(sidebarOpen);
  if (sidebarOpen && mobileSidebar()) byId("sidebar-close").focus();
});
function closeSidebar() { sidebarOpen = false; setSidebar(false); byId("sidebar-toggle").focus(); }
byId("sidebar-close").addEventListener("click", closeSidebar);
byId("sidebar-backdrop").addEventListener("click", closeSidebar);
if (typeof matchMedia === "function") {
  matchMedia("(max-width:650px)").addEventListener("change", () => {
    sidebarOpen = !mobileSidebar(); setSidebar(sidebarOpen);
  });
}
teachers.forEach(teacher => {
  const button = document.createElement("button");
  button.type = "button"; button.className = "teacher-button"; button.disabled = !teacher.available;
  const icon = document.createElement("span"), label = document.createElement("span");
  icon.className = "teacher-icon"; icon.setAttribute("aria-hidden", "true"); icon.textContent = teacher.icon;
  label.textContent = teacher.name;
  if (teacher.available) {
    button.setAttribute("aria-current", "true");
    button.addEventListener("click", () => {
      returnToChat();
      byId("chat-title").textContent = teacher.name;
      if (typeof matchMedia === "function" && matchMedia("(max-width:650px)").matches) {
        sidebarOpen = false; setSidebar(false);
      }
      byId("question").focus();
    });
  } else {
    const status = document.createElement("small"); status.textContent = "Pròximament"; label.append(status);
  }
  button.append(icon, label); byId("teachers").append(button);
});
byId("new-chat").addEventListener("click", () => {
  if (!authenticated || pending) return;
  returnToChat();
  const separator = document.createElement("p"); separator.className = "chat-divider";
  separator.textContent = "Nou xat local · Les preguntes són independents. Els missatges anteriors continuen en aquesta pàgina.";
  messages.append(separator);
  byId("question").value = "";
  byId("question").style.height = "auto"; byId("counter").textContent = "0 / 2000";
  notice(byId("chat-error"), ""); byId("details-panel").hidden = true;
  scrollLatest(true); byId("question").focus();
});
function showDetails(title, paragraphs) {
  byId("details-title").textContent = title;
  const body = byId("details-content"); body.replaceChildren();
  paragraphs.forEach(text => { const p = document.createElement("p"); p.textContent = text; body.append(p); });
  closeProfile(false);
  if (mobileSidebar()) { sidebarOpen = false; setSidebar(false); }
  byId("details-panel").hidden = false; byId("details-close").focus();
}
byId("details-close").addEventListener("click", () => {
  byId("details-panel").hidden = true; byId(sidebarOpen ? "profile-toggle" : "sidebar-toggle").focus();
});
byId("settings-open").addEventListener("click", () => showSettings());
byId("settings-back").addEventListener("click", () => returnToChat());
byId("profile-open").addEventListener("click", async () => {
  closeProfile(false);
  try {
    const response = await fetch("/demo/profile", {credentials: "same-origin", cache: "no-store", redirect: "error"});
    if (!response.ok) { if (response.status === 401) lock(); else throw new Error("profile"); return; }
    const data = await response.json();
    if (authenticated) showDetails("Perfil", [
      "Nom: " + data.username,
      data.role === "student" ? "Perfil d'alumne" : "Accés compartit de demostració, sense compte personal.",
      "Sessió temporal. No es desen preguntes ni respostes. L'edició i baixa del compte encara no estan disponibles."
    ]);
  } catch { notice(byId("chat-error"), "No es pot consultar el perfil ara mateix."); }
});
byId("show-registration").addEventListener("click", () => {
  byId("registration-form").hidden = !byId("registration-form").hidden;
  if (!byId("registration-form").hidden) byId("register-name").focus();
});
function accountError(error) {
  if (error.status === 401) return "Usuari o contrasenya incorrectes.";
  if (error.status === 409) return "No es pot registrar aquest nom. Tria'n un altre o inicia sessió.";
  if (error.status === 429) return "Massa intents. Espera un minut.";
  if (error.status === 422) return "Revisa el nom (3–32 lletres, números o guions) i la contrasenya (16–256 caràcters).";
  return "Els comptes no estan disponibles. Consulta l'operador.";
}
byId("registration-form").addEventListener("submit", async event => {
  event.preventDefault(); notice(byId("account-error"), ""); notice(byId("account-notice"), "");
  const password = byId("register-password").value, confirmation = byId("register-confirmation").value;
  if (password !== confirmation) { notice(byId("account-error"), "Les contrasenyes no coincideixen."); return; }
  byId("register-button").disabled = true;
  try {
    await post("/demo/register", {username: byId("register-name").value, password, password_confirmation: confirmation});
    byId("account-name").value = byId("register-name").value;
    byId("registration-form").hidden = true;
    notice(byId("account-notice"), "Compte creat. Ja pots iniciar sessió amb el teu usuari.");
    byId("account-password").focus();
  } catch (error) { notice(byId("account-error"), accountError(error)); }
  finally {
    byId("register-password").value = ""; byId("register-confirmation").value = "";
    byId("register-button").disabled = false;
  }
});
byId("account-login-form").addEventListener("submit", async event => {
  event.preventDefault(); notice(byId("account-error"), "");
  byId("account-login-button").disabled = true;
  try {
    await post("/demo/account/login", {username: byId("account-name").value, password: byId("account-password").value});
    const check = await fetch("/demo/session", {credentials: "same-origin", cache: "no-store", redirect: "error"});
    if (!check.ok) throw new Error("cookie");
    unlock(await check.json());
  } catch (error) { notice(byId("account-error"), accountError(error)); }
  finally { byId("account-password").value = ""; byId("account-login-button").disabled = false; }
});
(async () => {
  try {
    const response = await fetch("/demo/config", {credentials: "same-origin", cache: "no-store", redirect: "error"});
    const data = response.ok ? await response.json() : {};
    const enabled = data.registration_enabled === true;
    byId("account-login-form").hidden = !enabled;
    byId("show-registration").hidden = !enabled;
    byId("registration-status").textContent = enabled
      ? "Crea un compte d'alumne per accedir a l'espai privat."
      : "Registre no disponible. Pots utilitzar l'accés de demostració facilitat per l'operador.";
  } catch { byId("registration-status").textContent = "No es pot comprovar la disponibilitat dels comptes."; }
})();

function closeProfile(restore = true) {
  byId("profile-menu").hidden = true;
  byId("profile-toggle").setAttribute("aria-expanded", "false");
  if (restore) byId("profile-toggle").focus();
}
const menuItems = () => [byId("profile-open"), byId("settings-open"), byId("logout")];
byId("profile-toggle").addEventListener("click", () => {
  const open = byId("profile-menu").hidden;
  byId("profile-menu").hidden = !open;
  byId("profile-toggle").setAttribute("aria-expanded", String(open));
  if (open) menuItems()[0].focus();
});
byId("profile-menu").addEventListener("keydown", event => {
  const items = menuItems(), current = items.indexOf(event.target);
  if (["ArrowDown", "ArrowUp", "Home", "End"].includes(event.key)) {
    event.preventDefault();
    const next = event.key === "Home" ? 0 : event.key === "End" ? items.length - 1 :
      (current + (event.key === "ArrowDown" ? 1 : -1) + items.length) % items.length;
    items[next].focus();
  }
  if (event.key === "Tab") { event.preventDefault(); closeProfile(); }
});
workspace.addEventListener("keydown", event => {
  if (event.defaultPrevented) return;
  if (event.key === "Escape") {
    if (!byId("model-menu").hidden) { event.preventDefault(); closeModels(); return; }
    if (!byId("profile-menu").hidden) { event.preventDefault(); closeProfile(); }
    else if (!byId("details-panel").hidden) {
      event.preventDefault(); byId("details-panel").hidden = true; byId(sidebarOpen ? "profile-toggle" : "sidebar-toggle").focus();
    } else if (sidebarOpen && mobileSidebar()) { event.preventDefault(); closeSidebar(); }
  }
  if (!event.defaultPrevented && event.key === "Tab" && sidebarOpen && mobileSidebar()) {
    const controls = [...byId("sidebar").querySelectorAll("a, button:not(:disabled), summary")].filter(el => el.getClientRects().length);
    const first = controls[0], last = controls[controls.length - 1];
    if (event.shiftKey && event.target === first) { event.preventDefault(); last.focus(); }
    else if (!event.shiftKey && event.target === last) { event.preventDefault(); first.focus(); }
  }
});
workspace.addEventListener("click", event => {
  if (!byId("profile-menu").contains(event.target) && !byId("profile-toggle").contains(event.target)) closeProfile(false);
});

function showSettings() {
  if (!authenticated) return;
  if (!settingsActive) chatScroll = messages.scrollTop;
  settingsActive = true; closeProfile(false); closeModels(false);
  byId("details-panel").hidden = true;
  byId("chat-content").hidden = true; byId("settings-view").hidden = false;
  byId("scope-control").hidden = true; byId("model-control").hidden = true;
  byId("chat-title").textContent = "Ajustes";
  byId("settings-account").textContent = sessionUser.username + (sessionUser.role === "student" ? " · Alumne" : " · Sessió de demostració");
  if (mobileSidebar()) { sidebarOpen = false; setSidebar(false); }
  byId("chat-title").focus();
  refreshModels(false);
}
function returnToChat() {
  if (!settingsActive) return;
  settingsActive = false;
  byId("settings-view").hidden = true; byId("chat-content").hidden = false;
  byId("scope-control").hidden = false; byId("model-control").hidden = false;
  byId("chat-title").textContent = "Seguretat Informàtica";
  messages.scrollTop = chatScroll; byId("question").focus();
}
function closeModels(restore = true) {
  byId("model-menu").hidden = true; byId("model-toggle").setAttribute("aria-expanded", "false");
  if (restore) byId("model-toggle").focus();
}
function modelOption(value, label) {
  const button = document.createElement("button");
  button.type = "button"; button.className = "model-option";
  button.setAttribute("role", "menuitemradio");
  button.setAttribute("aria-checked", String(selectedModel === value));
  button.textContent = label;
  button.addEventListener("click", () => {
    if (pending) return;
    selectedModel = value;
    byId("model-toggle").textContent = (value || "Auto") + " ▾";
    closeModels();
  });
  return button;
}
async function refreshModels(focusFirst) {
  byId("model-options").replaceChildren(modelOption(null, "Auto — model predeterminat"));
  notice(byId("model-status"), "Consultant models…");
  try {
    const response = await fetch("/demo/models", {credentials:"same-origin",cache:"no-store",redirect:"error"});
    if (response.status === 401) { lock(); return; }
    if (!response.ok) throw new Error("models");
    const data = await response.json();
    if (!authenticated) return;
    byId("settings-models").textContent = "Predeterminat: " + data.default_model + ". Selecció: " + (selectedModel || "Auto") + ".";
    byId("settings-version").textContent = "pAImon · Versió " + data.version;
    byId("model-options").replaceChildren(modelOption(null, "Auto — " + data.default_model + " (predeterminat)"));
    data.models.forEach(name => byId("model-options").append(modelOption(name, name)));
    notice(byId("model-status"), data.available ? (selectedModel && !data.models.includes(selectedModel)
      ? "El model seleccionat ja no figura disponible. Pots triar Auto." : "")
      : "No es pot consultar la llista ara mateix. Auto continua disponible.");
  } catch {
    notice(byId("model-status"), "No es pot consultar la llista ara mateix. Auto continua disponible.");
    byId("settings-models").textContent = "No es pot consultar la configuració de models ara mateix.";
  }
  if (focusFirst && !byId("model-menu").hidden) byId("model-options").firstElementChild.focus();
}
byId("model-toggle").addEventListener("click", () => {
  if (!byId("model-menu").hidden) { closeModels(); return; }
  closeProfile(false); byId("model-menu").hidden = false;
  byId("model-toggle").setAttribute("aria-expanded", "true");
  refreshModels(true);
});
byId("model-menu").addEventListener("keydown", event => {
  const items = [...byId("model-options").children], index = items.indexOf(event.target);
  if (event.key === "Escape" || event.key === "Tab") { event.preventDefault(); closeModels(); return; }
  if (["ArrowDown","ArrowUp","Home","End"].includes(event.key)) {
    event.preventDefault();
    const next = event.key === "Home" ? 0 : event.key === "End" ? items.length - 1 :
      (index + (event.key === "ArrowDown" ? 1 : -1) + items.length) % items.length;
    if (items[next]) items[next].focus();
  }
});
workspace.addEventListener("click", event => {
  if (!byId("model-menu").contains(event.target) && !byId("model-toggle").contains(event.target)) closeModels(false);
});
