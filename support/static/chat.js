"use strict";

const demo = document.body.dataset.mode === "demo";
const composer = document.querySelector("#composer");
const input = document.querySelector("#message");
const send = document.querySelector("#send");
const reset = document.querySelector("#reset");
const retry = document.querySelector("#retry");
const welcome = document.querySelector("#welcome");
const thread = document.querySelector("#thread");
const messages = document.querySelector("#messages");
const pending = document.querySelector("#pending");
const failure = document.querySelector("#failure");
const questions = document.querySelectorAll(".questions button");
let conversationId = crypto.randomUUID();
let activeRequest = null;
let failedMessage = "";
let timeoutSeconds = 120;

function refreshControls() {
  const blocked = activeRequest !== null;
  send.disabled = blocked || !input.value.trim();
  reset.disabled = !messages.childElementCount && !input.value;
  retry.disabled = blocked || !failedMessage;
  questions.forEach(button => { button.disabled = blocked; });
  pending.hidden = !activeRequest;
}

async function loadSettings() {
  const model = document.querySelector("#model");
  const state = document.querySelector("#key-state");
  const configure = document.querySelector("#configure");
  try {
    const response = await fetch(document.body.dataset.settingsUrl, { signal: AbortSignal.timeout(15000) });
    if (!response.ok) throw new Error();
    const settings = await response.json();
    model.textContent = (demo ? "預設模型 · " : "模型 · ") + settings.model;
    state.textContent = settings.has_api_key ? "金鑰已儲存" : "本機查詢可用";
    configure.hidden = settings.has_api_key;
    timeoutSeconds = settings.timeout_seconds;
  } catch {
    model.textContent = "無法讀取客服設定";
    state.textContent = "";
    configure.hidden = false;
  }
  refreshControls();
}

function appendMessage(author, text, status) {
  const turn = document.createElement("div");
  turn.className = "turn " + author;
  const speaker = document.createElement("div");
  speaker.className = "speaker";
  speaker.textContent = author === "user" ? "你" : (demo ? "模擬客服" : "AI 客服");
  turn.append(speaker);
  if (typeof status === "string" && status.trim()) {
    const tool = document.createElement("div");
    tool.className = "tool";
    tool.textContent = "工具 · " + status;
    turn.append(tool);
  }
  const bubble = document.createElement("div");
  bubble.className = "bubble";
  bubble.textContent = text;
  turn.append(bubble);
  messages.append(turn);
}

function showDraft(draft) {
  const card = document.createElement("section");
  card.className = "ticket-draft";
  const label = { create_ticket: "建立工單", update_ticket: "更新工單", close_ticket: "結案" }[draft.action];
  const title = document.createElement("strong");
  title.textContent = label + (draft.ticket_id ? " #" + draft.ticket_id : "") + " · " + draft.subject;
  const body = document.createElement("p");
  body.textContent = draft.description;
  const feedback = document.createElement("div");
  feedback.setAttribute("role", "status");
  const actions = document.createElement("div");
  const cid = conversationId;
  for (const cancel of [false, true]) {
    const button = document.createElement("button");
    button.type = "button";
    button.textContent = cancel ? "取消" : "確認" + label;
    button.addEventListener("click", async () => {
      if (cid !== conversationId || actions.hidden) return;
      actions.hidden = true;
      feedback.textContent = "處理中…";
      try {
        const response = await fetch(document.body.dataset.confirmUrl, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ token: draft.token, conversation_id: cid, cancel }),
          signal: AbortSignal.timeout(15000),
        });
        const data = await response.json();
        if (!response.ok || !data.success || data.conversation_id !== cid) {
          feedback.textContent = data.message || "無法確認草稿，請查看我的工單。";
          return;
        }
        feedback.textContent = data.reply;
      } catch {
        feedback.textContent = "未收到確認結果，請查看我的工單。";
      }
    });
    actions.append(button);
  }
  card.append(title, body, actions, feedback);
  messages.append(card);
}

function showFailure(message, reason) {
  failedMessage = message;
  document.querySelector("#error").textContent = reason;
  failure.hidden = false;
}

async function submitMessage(message, retrying = false) {
  if (activeRequest || !message) return;
  const request = new AbortController();
  activeRequest = request;
  const timer = setTimeout(() => request.abort(), (timeoutSeconds + 5) * 1000);
  failedMessage = "";
  failure.hidden = true;
  welcome.hidden = true;
  if (!retrying) appendMessage("user", message);
  refreshControls();
  thread.scrollTop = thread.scrollHeight;

  try {
    const response = await fetch(document.body.dataset.chatUrl, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ conversation_id: conversationId, message }),
      signal: request.signal,
    });
    const data = await response.json();
    if (activeRequest !== request) return;
    if (!response.ok || !data?.success) {
      showFailure(message, data?.message || "請求失敗，請稍後再試。");
    } else if (data.conversation_id !== conversationId) {
      showFailure(message, "回覆與目前對話不符，請重新傳送。");
    } else if (typeof data.reply !== "string" || !data.reply.trim()) {
      showFailure(message, "客服沒有回覆，請重新傳送。");
    } else {
      appendMessage("assistant", data.reply, data.tool_status);
      if (data.draft) showDraft(data.draft);
    }
  } catch (error) {
    if (activeRequest !== request) return;
    let reason = "無法連線至客服，請稍後重試。";
    if (error.name === "AbortError") reason = "客服回應逾時，請稍後再試。";
    if (error.name === "SyntaxError") reason = "客服回應格式異常，請重新傳送。";
    showFailure(message, reason);
  } finally {
    clearTimeout(timer);
    if (activeRequest === request) {
      activeRequest = null;
      refreshControls();
      thread.scrollTop = thread.scrollHeight;
    }
  }
}

composer.addEventListener("submit", event => {
  event.preventDefault();
  const message = input.value.trim();
  if (!message || activeRequest) return;
  input.value = "";
  submitMessage(message);
  input.focus();
});
input.addEventListener("input", refreshControls);
input.addEventListener("keydown", event => {
  if (event.key === "Enter" && !event.shiftKey && !event.isComposing && event.keyCode !== 229) {
    event.preventDefault();
    composer.requestSubmit();
  }
});
questions.forEach(button => {
  button.addEventListener("click", () => {
    if (!button.dataset.fill) return submitMessage(button.textContent.trim());
    input.value = button.dataset.fill;
    input.focus();
    refreshControls();
  });
});
retry.addEventListener("click", () => submitMessage(failedMessage, true));
reset.addEventListener("click", () => {
  activeRequest?.abort();
  activeRequest = null;
  conversationId = crypto.randomUUID();
  messages.replaceChildren();
  failedMessage = "";
  input.value = "";
  welcome.hidden = false;
  failure.hidden = true;
  refreshControls();
  thread.scrollTop = 0;
  input.focus();
});

refreshControls();
window.addEventListener("pageshow", loadSettings);
window.addEventListener("focus", loadSettings);

if (document.body.classList.contains("embedded") && window.parent !== window) {
  const parentOrigin = window.location.origin;
  window.parent.postMessage("hydra:chat-ready", parentOrigin);
  document.addEventListener("keydown", event => {
    if (event.key === "Escape" && !event.isComposing) {
      window.parent.postMessage("hydra:chat-close", parentOrigin);
    }
  });
}
