import { carrySockAcrossPages } from "./motion.js";

const COUNT_KEY = "meias-run:contagem";
const NOTICE_DURATION_MS = 6000;

let noticeTimer;

function refreshCartCount() {
  const badge = document.getElementById("carrinho-topo");

  if (!badge) {
    return;
  }

  const count = Number(badge.textContent);
  const previous = sessionStorage.getItem(COUNT_KEY);
  sessionStorage.setItem(COUNT_KEY, String(count));
  badge.hidden = count === 0;

  if (previous !== null && count > Number(previous)) {
    badge.classList.remove("pulsando");
    void badge.offsetWidth;
    badge.classList.add("pulsando");
  }
}

function floatNotices() {
  const notices = document.getElementById("avisos");

  if (!notices?.childElementCount) {
    return;
  }

  notices.classList.add("avisos-flutuante");
  clearTimeout(noticeTimer);

  if (!notices.querySelector(".aviso-erro")) {
    noticeTimer = setTimeout(() => notices.replaceChildren(), NOTICE_DURATION_MS);
  }
}

function findNextFocus({ target, requestConfig }) {
  if (target.id === "adicionado") {
    return requestConfig.elt.querySelector("button");
  }

  if (target.id === "carrinho") {
    const { variant } = requestConfig.parameters;
    const stepper = document.querySelector(`#menos-${variant}:enabled, #mais-${variant}:enabled`);
    return stepper ?? document.getElementById("conteudo");
  }

  return null;
}

function restoreFocus(detail) {
  if (document.activeElement === document.body) {
    findNextFocus(detail)?.focus({ preventScroll: true });
  }
}

window.addEventListener("pageswap", (event) => {
  carrySockAcrossPages(event.viewTransition, event.activation?.entry?.url);
});

window.addEventListener("pagereveal", (event) => {
  carrySockAcrossPages(event.viewTransition, window.navigation?.activation?.from?.url);
});

window.addEventListener("pageshow", refreshCartCount);

document.addEventListener("htmx:oobAfterSwap", ({ detail }) => {
  if (detail.target.id === "avisos") {
    floatNotices();
  }
});

document.addEventListener("htmx:afterSettle", ({ detail }) => {
  refreshCartCount();
  restoreFocus(detail);
});

document.querySelector("[aria-invalid=true]")?.focus();
