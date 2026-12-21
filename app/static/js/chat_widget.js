"use strict";

(() => {
  const launcher = document.querySelector(".support-launcher");
  const panel = document.querySelector("#support-panel");
  const closeButton = document.querySelector("#support-close");
  const frame = document.querySelector("#support-frame");
  const notice = document.querySelector("#support-notice");
  const status = document.querySelector("#support-status");
  const retry = document.querySelector("#support-retry");
  let timeout;

  function connect() {
    clearTimeout(timeout);
    retry.hidden = true;
    notice.hidden = false;
    status.textContent = "正在連線至客服…";
    frame.src = frame.dataset.src;
    timeout = setTimeout(() => {
      status.textContent = "聊天室載入逾時，請重試。";
      retry.hidden = false;
    }, 5000);
  }

  function setOpen(open) {
    panel.hidden = !open;
    launcher.setAttribute("aria-expanded", String(open));
    if (open) {
      if (!frame.hasAttribute("src")) connect();
      closeButton.focus();
    } else {
      launcher.focus();
    }
  }

  window.addEventListener("message", event => {
    if (event.origin !== window.location.origin || event.source !== frame.contentWindow) return;
    if (event.data === "hydra:chat-ready") {
      clearTimeout(timeout);
      notice.hidden = true;
      frame.hidden = false;
    } else if (event.data === "hydra:chat-close" && !panel.hidden) {
      setOpen(false);
    }
  });
  launcher.addEventListener("click", () => setOpen(panel.hidden));
  closeButton.addEventListener("click", () => setOpen(false));
  retry.addEventListener("click", connect);
  panel.addEventListener("keydown", event => {
    if (event.key === "Escape") setOpen(false);
  });
})();
