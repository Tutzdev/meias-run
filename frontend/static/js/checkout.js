const PENDING_KEY = "meias-run:enviar-pedido";

function rememberSubmission(form) {
  sessionStorage.setItem(PENDING_KEY, form.elements.checkout_key.value);
}

function setBusy(form, busy) {
  const button = form.querySelector("button");
  button.dataset.rotulo ??= button.textContent;
  button.textContent = busy ? button.dataset.enviando : button.dataset.rotulo;
  button.disabled = busy;
  form.setAttribute("aria-busy", String(busy));
}

function openWhatsAppOnce() {
  const link = document.querySelector("[data-enviar]");

  if (!link || sessionStorage.getItem(PENDING_KEY) !== link.dataset.enviar) {
    return;
  }

  sessionStorage.removeItem(PENDING_KEY);
  window.open(link.href, "_blank", "noopener");
}

const form = document.querySelector("[data-finalizar]");

if (form) {
  form.addEventListener("submit", () => {
    rememberSubmission(form);
    setBusy(form, true);
  });

  window.addEventListener("pageshow", () => setBusy(form, false));
}

openWhatsAppOnce();
document.addEventListener("htmx:afterSettle", openWhatsAppOnce);
