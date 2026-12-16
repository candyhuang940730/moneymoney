"use strict";

const form = document.querySelector("#settings");
const fields = document.querySelector("#fields");
const key = document.querySelector("#key");
const model = document.querySelector("#model");
const timeout = document.querySelector("#timeout");
const clearButton = document.querySelector("#clear");
const revealButton = document.querySelector("#reveal");
const keyState = document.querySelector("#key-state");
const modelOptions = document.querySelector("#model-options");
const feedback = document.querySelector("#feedback");
const reloadButton = document.querySelector("#reload");
let busy = false;
let loaded = false;

function notify(message, state = "") {
  feedback.dataset.state = state;
  feedback.textContent = message;
}

function showKey(visible) {
  key.type = visible ? "text" : "password";
  revealButton.textContent = visible ? "隱藏" : "顯示";
  revealButton.setAttribute("aria-pressed", String(visible));
}

function showSettings(settings) {
  model.value = settings.model;
  timeout.value = settings.timeout_seconds;
  key.value = "";
  showKey(false);
  keyState.textContent = settings.has_api_key ? "金鑰已儲存" : "尚未設定金鑰";
  keyState.classList.toggle("saved", settings.has_api_key);
  key.placeholder = settings.has_api_key ? "留白沿用已存金鑰" : "輸入個人 API Key";
  clearButton.hidden = !settings.has_api_key;
  if (!modelNames.length || !settings.has_api_key) modelNames = [settings.model];
  loaded = true;
}

const picker = document.querySelector(".model-picker");
const toggle = document.querySelector("#model-toggle");
let modelNames = [];
let activeIndex = -1;

function closeModels() {
  modelOptions.hidden = true;
  model.setAttribute("aria-expanded", "false");
  model.removeAttribute("aria-activedescendant");
  activeIndex = -1;
}

function highlightModel(index) {
  const options = modelOptions.querySelectorAll('[role="option"]');
  if (!options.length) return;
  options[activeIndex]?.classList.remove("active");
  activeIndex = (index + options.length) % options.length;
  const option = options[activeIndex];
  option.classList.add("active");
  model.setAttribute("aria-activedescendant", option.id);
  option.scrollIntoView({ block: "nearest" });
}

function openModels(filter = "") {
  if (busy || !loaded) return;
  const query = filter.trim().toLowerCase();
  const names = modelNames.filter(name => name.toLowerCase().includes(query));
  closeModels();
  modelOptions.replaceChildren();
  for (const [index, name] of names.entries()) {
    const item = document.createElement("li");
    item.id = "model-option-" + index;
    item.setAttribute("role", "option");
    item.setAttribute("aria-selected", String(name === model.value));
    item.textContent = name;
    modelOptions.append(item);
  }
  if (!names.length) {
    const item = document.createElement("li");
    item.className = "no-models";
    item.setAttribute("role", "presentation");
    item.textContent = "沒有相符的模型，可直接使用輸入的名稱。";
    modelOptions.append(item);
  }
  const rect = picker.getBoundingClientRect();
  const bottom = window.innerHeight - rect.bottom;
  modelOptions.classList.toggle("above", bottom < 220 && rect.top > bottom);
  modelOptions.hidden = false;
  model.setAttribute("aria-expanded", "true");
  modelOptions.scrollTop = 0;
  modelOptions.querySelector('[aria-selected="true"]')?.scrollIntoView({ block: "nearest" });
}

function selectModel(option) {
  model.value = option.textContent;
  closeModels();
  model.focus();
  notify("");
}

toggle.addEventListener("click", () => {
  model.focus();
  if (modelOptions.hidden) openModels();
  else closeModels();
});
model.addEventListener("click", () => openModels());
model.addEventListener("input", event => {
  if (!event.isComposing) openModels(model.value);
});
model.addEventListener("compositionend", () => openModels(model.value));
model.addEventListener("keydown", event => {
  if (event.isComposing || event.keyCode === 229) return;
  if (event.key === "ArrowDown" || event.key === "ArrowUp") {
    event.preventDefault();
    if (modelOptions.hidden) openModels();
    const direction = event.key === "ArrowDown" ? 1 : -1;
    if (activeIndex === -1) {
      const selected = modelOptions.querySelector('[aria-selected="true"]');
      activeIndex = selected ? Array.from(modelOptions.children).indexOf(selected) : -1;
    }
    highlightModel(activeIndex === -1 ? (direction === 1 ? 0 : -1) : activeIndex + direction);
  } else if (event.key === "Enter" && !modelOptions.hidden) {
    event.preventDefault();
    if (activeIndex >= 0) selectModel(modelOptions.children[activeIndex]);
    else closeModels();
  } else if (event.key === "Escape" || event.key === "Tab") {
    closeModels();
  }
});
modelOptions.addEventListener("mousedown", event => event.preventDefault());
modelOptions.addEventListener("click", event => {
  const option = event.target.closest('[role="option"]');
  if (option) selectModel(option);
});
document.addEventListener("pointerdown", event => {
  if (!picker.contains(event.target)) closeModels();
});
picker.addEventListener("focusout", event => {
  if (!picker.contains(event.relatedTarget)) closeModels();
});

const progress = {
  load: "讀取本機設定中…",
  save: "儲存中…",
  models: "正在取得可用模型…",
  test: "正在等候模型回覆…",
  "clear-key": "正在清除金鑰…",
};

async function perform(action) {
  if (busy) return;
  const load = action === "load";
  const clear = action === "clear-key";
  if (!load && !clear) {
    if (!timeout.reportValidity()) return;
    if (action !== "models" && !model.reportValidity()) return;
  }
  if (clear && !window.confirm("清除已儲存的 API Key？模型和逾時將沿用上次儲存的設定。")) return;

  const payload = clear ? {} : {
    api_key: key.value,
    model: model.value.trim(),
    timeout_seconds: timeout.valueAsNumber,
  };
  closeModels();
  busy = true;
  fields.disabled = true;
  reloadButton.hidden = true;
  showKey(false);
  notify(progress[action]);
  const controller = new AbortController();
  const networkTest = action === "models" || action === "test";
  const seconds = networkTest ? payload.timeout_seconds + 5 : 15;
  const timer = setTimeout(() => controller.abort(), seconds * 1000);
  try {
    const options = { signal: controller.signal };
    if (!load) {
      options.method = "POST";
      options.headers = { "Content-Type": "application/json" };
      options.body = JSON.stringify(payload);
    }
    const settingsUrl = document.body.dataset.settingsUrl;
    const response = await fetch(load ? settingsUrl : settingsUrl + "/" + action, options);
    const data = await response.json();
    if (!response.ok) {
      notify(data.message || "無法完成請求，請稍後再試。", "error");
      return;
    }
    if (action === "models") {
      modelNames = data.models;
      fields.disabled = false;
      busy = false;
      model.focus();
      openModels();
      notify("已載入 " + data.models.length + " 個模型，可在模型欄選取。", "ok");
    } else if (action === "test") {
      notify("連線成功，模型已回覆。耗時 " + (data.elapsed_ms / 1000).toFixed(2) + " 秒。", "ok");
    } else {
      showSettings(data);
      notify(load ? "" : (clear ? "已清除金鑰。" : "設定已儲存。"), "ok");
    }
  } catch (error) {
    if (error.name === "AbortError") {
      notify("等候回應逾時，請重新整理確認狀態。", "error");
    } else if (error instanceof SyntaxError) {
      notify("本機設定服務回傳的資料格式異常。", "error");
    } else {
      notify("無法連線至客服設定頁，請稍後重試。", "error");
    }
  } finally {
    clearTimeout(timer);
    busy = false;
    fields.disabled = !loaded;
    if (!loaded) {
      keyState.textContent = "讀取失敗";
      reloadButton.hidden = false;
    }
  }
}

form.addEventListener("submit", event => {
  event.preventDefault();
  perform("save");
});
form.addEventListener("input", event => {
  if (event.target === key) {
    closeModels();
    modelNames = model.value.trim() ? [model.value.trim()] : [];
  }
  notify("");
});
revealButton.addEventListener("click", () => showKey(key.type === "password"));
clearButton.addEventListener("click", () => perform("clear-key"));
reloadButton.addEventListener("click", () => perform("load"));
document.querySelector("#models").addEventListener("click", () => perform("models"));
document.querySelector("#test").addEventListener("click", () => perform("test"));
perform("load");
