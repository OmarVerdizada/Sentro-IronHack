(() => {
  const launcher = document.querySelector("#copilot-launcher");
  const popup = document.querySelector("#copilot-popup");
  const closeButton = document.querySelector("#copilot-close-btn");
  const newButton = document.querySelector("#copilot-new-btn");
  const expandButton = document.querySelector("#copilot-expand-btn");
  const form = document.querySelector("#copilot-form");
  const input = document.querySelector("#copilot-input");
  const send = document.querySelector("#copilot-send-btn");
  const messages = document.querySelector("#copilot-messages");
  const empty = document.querySelector("#copilot-empty");
  const meta = document.querySelector("#copilot-meta");
  const insightsHost = document.querySelector("#copilot-insights");
  const badge = document.querySelector("#copilot-insight-badge");
  if (!launcher || !popup || !form) return;

  const conversationKey = "dspm-copilot-conversation-id";
  let conversationId = sessionStorage.getItem(conversationKey) || "";
  let controller = null;

  const escape = (value = "") => String(value).replace(/[&<>"']/g, (char) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[char]);
  const formatInline = (value = "") => escape(value)
    .replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>")
    .replace(/`([^`]+)`/g, "<code>$1</code>")
    .replace(/(\/api\/v1\/copilot\/artifacts\/[a-f0-9]{32}(?:\?[^\s)]*)?)/g, '<a href="$1" target="_blank" rel="noopener">Open generated report</a>');

  function renderAnswer(value = "") {
    const lines = String(value).split(/\r?\n/);
    const blocks = [];
    let list = [];
    const flushList = () => { if (list.length) { blocks.push(`<ul>${list.join("")}</ul>`); list = []; } };
    lines.forEach((line) => {
      const text = line.trim();
      if (!text) { flushList(); return; }
      if (/^[-•]\s+/.test(text)) { list.push(`<li>${formatInline(text.replace(/^[-•]\s+/, ""))}</li>`); return; }
      flushList();
      if (/^(#{1,3}\s+|[A-Z][^.!?]{2,48}:$)/.test(text)) blocks.push(`<h4>${formatInline(text.replace(/^#{1,3}\s+/, ""))}</h4>`);
      else blocks.push(`<p>${formatInline(text)}</p>`);
    });
    flushList();
    return blocks.join("");
  }

  function open() {
    popup.classList.remove("hidden");
    launcher.setAttribute("aria-expanded", "true");
    launcher.setAttribute("aria-label", "Close AI Copilot");
    launcher.title = "Close AI Copilot";
    input.focus();
    loadInsights();
  }
  function close() {
    popup.classList.add("hidden");
    popup.classList.remove("fullscreen");
    launcher.setAttribute("aria-expanded", "false");
    launcher.setAttribute("aria-label", "Open AI Copilot");
    launcher.title = "AI Copilot";
  }
  function resetConversation() {
    if (controller) controller.abort();
    conversationId = "";
    sessionStorage.removeItem(conversationKey);
    messages.querySelectorAll(".copilot-message").forEach((item) => item.remove());
    empty?.classList.remove("hidden");
    meta.innerHTML = "<span>New conversation · grounded in your latest authorized scan</span>";
    input.value = "";
    input.style.height = "auto";
    setBusy(false);
    input.focus();
  }
  function addMessage(role, text, extra = "") {
    empty?.classList.add("hidden");
    const item = document.createElement("article");
    item.className = `copilot-message ${role} ${extra}`.trim();
    const assistant = role.includes("assistant");
    item.innerHTML = `${assistant ? '<span class="copilot-message-avatar" aria-hidden="true">S</span>' : ""}<div class="copilot-message-content"><span class="copilot-message-role">${assistant ? "SENTRO Copilot" : "You"}</span><div class="copilot-message-body">${renderAnswer(text)}</div></div>`;
    messages.appendChild(item);
    messages.scrollTop = messages.scrollHeight;
    return item;
  }
  function setBusy(busy) {
    send.disabled = !busy && !input.value.trim();
    send.classList.toggle("is-stopping", busy);
    send.setAttribute("aria-label", busy ? "Stop response" : "Send message");
    input.readOnly = busy;
  }
  async function request(path, payload, method = "POST", signal) {
    const response = await fetch(path, { method, headers: authHeaders(), body: payload ? JSON.stringify(payload) : undefined, signal });
    if (!response.ok) throw new Error(await response.text() || `Request failed (${response.status})`);
    return response.json();
  }
  async function ask(text) {
    addMessage("user", text);
    meta.innerHTML = '<span class="copilot-working"><i></i>Analyzing authorized scan evidence…</span>';
    controller = new AbortController();
    setBusy(true);
    const typing = addMessage("assistant", "Thinking…", "typing");
    try {
      const payload = { message: text, selected_language_source: "absent" };
      if (conversationId) payload.conversation_id = conversationId;
      const data = await request("/api/v1/copilot/chat", payload, "POST", controller.signal);
      typing.remove();
      conversationId = data.conversation_id || conversationId;
      if (conversationId) sessionStorage.setItem(conversationKey, conversationId);
      const answer = data.answer || data.error?.message || "Copilot could not produce an answer.";
      addMessage(data.error ? "assistant error" : "assistant", answer);
      meta.innerHTML = data.tools_used?.length ? `<span>Grounded response · ${escape(data.tools_used.join(" · "))}</span>` : "<span>Grounded in your latest authorized scan</span>";
    } catch (error) {
      typing.remove();
      addMessage("assistant error", error.name === "AbortError" ? "Response stopped." : "Copilot request failed. Check the model health and try again.");
      meta.innerHTML = `<span>${error.name === "AbortError" ? "Response stopped" : "Request failed"}</span>`;
    } finally {
      controller = null;
      setBusy(false);
      input.focus();
    }
  }
  async function loadInsights() {
    try {
      const data = await request("/api/v1/copilot/insights?limit=5", null, "GET");
      const rows = data.insights || [];
      badge.textContent = rows.length;
      badge.classList.toggle("hidden", !rows.length);
      insightsHost.classList.toggle("hidden", !rows.length);
      insightsHost.innerHTML = rows.map((item) => `<button type="button" data-insight-id="${escape(item.id)}"><i class="insight-severity ${escape(item.severity || "info")}"></i><span><strong>${escape(item.title?.en || item.title?.az || "Insight")}</strong><small>${escape(item.summary?.en || item.summary?.az || "")}</small></span><svg viewBox="0 0 24 24" aria-hidden="true"><path d="m9 18 6-6-6-6"></path></svg></button>`).join("");
    } catch { badge.classList.add("hidden"); }
  }

  launcher.addEventListener("click", () => {
    if (popup.classList.contains("hidden")) open();
    else close();
  });
  newButton?.addEventListener("click", resetConversation);
  closeButton.addEventListener("click", close);
  expandButton.addEventListener("click", () => popup.classList.toggle("fullscreen"));
  input.addEventListener("input", () => { send.disabled = !input.value.trim(); input.style.height = "auto"; input.style.height = `${Math.min(input.scrollHeight, 120)}px`; });
  input.addEventListener("keydown", (event) => { if (event.key === "Enter" && !event.shiftKey) { event.preventDefault(); form.requestSubmit(); } });
  form.addEventListener("submit", (event) => { event.preventDefault(); if (controller) { controller.abort(); return; } const text = input.value.trim(); if (!text) return; input.value = ""; ask(text); });
  messages.addEventListener("click", (event) => { const starter = event.target.closest("[data-copilot-prompt]"); if (!starter || controller) return; input.value = starter.dataset.copilotPrompt || ""; form.requestSubmit(); });
  insightsHost.addEventListener("click", async (event) => { const button = event.target.closest("[data-insight-id]"); if (!button) return; open(); try { const data = await request(`/api/v1/copilot/insights/${encodeURIComponent(button.dataset.insightId)}/action`, {}); conversationId = data.conversation_id || conversationId; addMessage("assistant", data.answer || "Insight reviewed."); loadInsights(); } catch { meta.textContent = "Insight action failed"; } });
  document.addEventListener("keydown", (event) => { if (event.key === "Escape" && !popup.classList.contains("hidden")) close(); });
  window.setTimeout(loadInsights, 1200);
})();
