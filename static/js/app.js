import { carrySockAcrossPages, stretch } from "./motion.js";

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
    stretch(badge);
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

window.addEventListener("pageswap", (event) => {
  carrySockAcrossPages(event.viewTransition, event.activation?.entry?.url);
});

window.addEventListener("pagereveal", (event) => {
  carrySockAcrossPages(event.viewTransition, window.navigation?.activation?.from?.url);
});

window.addEventListener("pageshow", refreshCartCount);

document.addEventListener("htmx:afterSettle", () => {
  refreshCartCount();
  floatNotices();
});
