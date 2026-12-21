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

// 一般 HTTP 的區網頁面可能沒有 randomUUID，使用 16 位元組隨機值識別對話。
function newConversationId() {
  const bytes = crypto.getRandomValues(new Uint8Array(16));
  return Array.from(bytes, byte => byte.toString(16).padStart(2, "0")).join("");
}

let conversationId = newConversationId();
let activeRequest = null;
let failedMessage = "";
let ready = demo;
let timeoutSeconds = 120;

function refreshControls() {
  const blocked = !ready || activeRequest !== null;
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
    if (configure) {
      state.textContent = settings.has_api_key ? "金鑰已儲存" : "尚未設定金鑰";
      configure.hidden = settings.has_api_key;
    } else {
      state.textContent = demo || settings.has_api_key ? "" : "客服尚未啟用，請聯絡主機管理者。";
    }
    ready = demo || settings.has_api_key;
    timeoutSeconds = settings.timeout_seconds;
  } catch {
    ready = demo;
    model.textContent = "無法讀取客服設定";
    state.textContent = "";
    if (configure) configure.hidden = false;
  }
  refreshControls();
}

function appendGiftLink(bubble, text) {
  let url;
  try {
    url = new URL(text);
  } catch {
    return;
  }
  if (!["http:", "https:"].includes(url.protocol) || url.pathname !== "/gift") return;
  const link = document.createElement("a");
  link.href = url.href;
  link.textContent = text;
  link.target = "_blank";
  link.rel = "noopener noreferrer";
  const copy = document.createElement("button");
  copy.type = "button";
  copy.textContent = "複製連結";
  copy.addEventListener("click", async () => {
    try {
      await navigator.clipboard.writeText(text);
      copy.textContent = "已複製";
    } catch {
      const range = document.createRange();
      range.selectNodeContents(link);
      const selection = window.getSelection();
      selection.removeAllRanges();
      selection.addRange(range);
      copy.textContent = "已選取，請手動複製";
    }
  });
  bubble.replaceChildren(link, document.createElement("br"), copy);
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
  if (author === "assistant" && status === "get_a_gift") appendGiftLink(bubble, text);
  turn.append(bubble);
  messages.append(turn);
}

function showConfirmation(token) {
  const cid = conversationId;
  const actions = document.createElement("div");
  actions.className = "questions";
  const status = document.createElement("div");
  status.setAttribute("role", "status");
  for (const cancel of [false, true]) {
    const button = document.createElement("button");
    button.type = "button";
    button.textContent = cancel ? "取消" : "確認送出";
    button.addEventListener("click", async () => {
      if (actions.hidden || cid !== conversationId) return;
      actions.hidden = true;
      status.textContent = "處理中…";
      try {
        const response = await fetch(document.body.dataset.chatUrl + "/confirm", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ conversation_id: cid, token, cancel }),
          signal: AbortSignal.timeout(15000),
        });
        const data = await response.json();
        if (response.ok && data.success && data.conversation_id === cid) {
          status.textContent = data.reply;
        } else {
          status.textContent = data.message || "無法確認，請查詢工單狀態。";
        }
      } catch {
        status.textContent = "未收到確認結果，請先查詢工單狀態。";
      }
    });
    actions.append(button);
  }
  messages.append(actions, status);
}

function showFailure(message, reason) {
  failedMessage = message;
  document.querySelector("#error").textContent = reason;
  failure.hidden = false;
}

async function submitMessage(message, retrying = false) {
  if (!ready || activeRequest || !message) return;
  const request = new AbortController();
  activeRequest = request;
  const timer = setTimeout(() => request.abort(), (2 * timeoutSeconds + 5) * 1000);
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
      if (data.confirmation) showConfirmation(data.confirmation);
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
  if (!message || activeRequest || !ready) return;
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
  button.addEventListener("click", () => submitMessage(button.textContent.trim()));
});
retry.addEventListener("click", () => submitMessage(failedMessage, true));
reset.addEventListener("click", () => {
  activeRequest?.abort();
  activeRequest = null;
  conversationId = newConversationId();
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
