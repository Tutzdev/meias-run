const PENDING_KEY = "meias-run:enviar-pedido";

function rememberSubmission(form) {
  sessionStorage.setItem(PENDING_KEY, form.elements.checkout_key.value);
}

function setBusy(form, busy) {
  form.querySelector("button").disabled = busy;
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
  form.querySelector("[aria-invalid=true]")?.focus();
}

openWhatsAppOnce();
document.addEventListener("htmx:afterSettle", openWhatsAppOnce);
