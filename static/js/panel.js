import { readSockColors } from "./photo-colors.js";

const MAX_SIDE = 1600;
const JPEG_QUALITY = 0.9;

let lastSubmitter = "";

async function shrinkJpeg(file) {
  const bitmap = await createImageBitmap(file);
  const scale = MAX_SIDE / Math.max(bitmap.width, bitmap.height);

  if (scale >= 1) {
    return file;
  }

  const canvas = document.createElement("canvas");
  canvas.width = Math.round(bitmap.width * scale);
  canvas.height = Math.round(bitmap.height * scale);
  canvas.getContext("2d").drawImage(bitmap, 0, 0, canvas.width, canvas.height);

  const blob = await new Promise((resolve) => canvas.toBlob(resolve, "image/jpeg", JPEG_QUALITY));
  return new File([blob], file.name, { type: "image/jpeg" });
}

async function lightenUpload(input) {
  const [file] = input.files;

  if (file?.type !== "image/jpeg") {
    return;
  }

  try {
    const lighter = await shrinkJpeg(file);

    if (input.files[0] === file) {
      const transfer = new DataTransfer();
      transfer.items.add(lighter);
      input.files = transfer.files;
    }
  } catch {
    return;
  }
}

function showPhoto(card, source) {
  const photo = card.querySelector(".cartela-foto");
  photo.dataset.saved ??= photo.getAttribute("src") ?? "";
  photo.hidden = !source;

  if (source) {
    photo.src = source;
  }
}

function pickPhoto(input) {
  const card = input.closest(".cartela");
  const removal = card.querySelector("[data-tirar-foto]");
  const [file] = input.files;

  if (!file) {
    return;
  }

  if (removal) {
    removal.checked = false;
  }

  showPhoto(card, URL.createObjectURL(file));
  paintFromPhoto(card, file);
  lightenUpload(input);
}

async function paintFromPhoto(card, file) {
  const paints = card.querySelector("[data-tintas]");

  if ("escolhidas" in paints.dataset) {
    return;
  }

  const colors = await readSockColors(file).catch(() => null);

  if (!colors || "escolhidas" in paints.dataset) {
    return;
  }

  const [base, accent] = paints.querySelectorAll("input[type=color]");
  base.value = colors.base;
  accent.value = colors.accent;
  base.dispatchEvent(new Event("input", { bubbles: true }));
}

function requireStock(card, isRemoved) {
  const sizes = [...card.querySelectorAll(".grade input[type=number]")];
  const isMissing = !isRemoved && sizes.every((input) => input.value === "" && input.validity.valid);
  sizes[0].setCustomValidity(isMissing ? "Coloque quantos pares você tem em pelo menos um tamanho." : "");
}

function isComplete(form) {
  form.elements.new_category.required = form.elements.category.value === "";

  for (const card of form.querySelectorAll(".cartela")) {
    const isRemoved = card.querySelector(".cartela-tirar input").checked;
    card.querySelector("input[type=text]").required = !isRemoved;
    requireStock(card, isRemoved);
  }

  return form.reportValidity();
}

function togglePhotoRemoval(checkbox) {
  const card = checkbox.closest(".cartela");
  const input = card.querySelector("[data-foto]");

  if (checkbox.checked) {
    input.value = "";
    showPhoto(card, "");
    return;
  }

  showPhoto(card, card.querySelector(".cartela-foto").dataset.saved);
}

function step(button) {
  const input = button.parentElement.querySelector("input[type=number]");
  const next = Number(input.value) + Number(button.dataset.passo);
  input.value = Math.min(Math.max(next, Number(input.min)), Number(input.max));
}

function returnFocus() {
  if (document.activeElement === document.body && lastSubmitter) {
    document.getElementById(lastSubmitter)?.focus();
  }
}

function setSending(form, isSending) {
  for (const button of form.querySelectorAll("button:not([type=button])")) {
    button.disabled = isSending;
  }
}

document.addEventListener("change", ({ target }) => {
  if (target.matches("[data-foto]")) {
    pickPhoto(target);
  } else if (target.matches("[data-tirar-foto]")) {
    togglePhotoRemoval(target);
  }
});

document.addEventListener("click", ({ target }) => {
  const button = target.closest("[data-passo]");

  if (button) {
    step(button);
  }
});

document.addEventListener("input", ({ target, isTrusted }) => {
  const paints = target.closest("[data-tintas]");

  if (paints && isTrusted && target.type === "color") {
    paints.dataset.escolhidas = "";
  }

  if (target.matches(".grade input")) {
    target.closest(".grade").querySelector("input").setCustomValidity("");
  }
});

document.addEventListener("submit", (event) => {
  const { target, submitter } = event;

  if (target.matches("[data-editor]") && !isComplete(target)) {
    event.preventDefault();
    return;
  }

  lastSubmitter = submitter?.id ?? "";
  setSending(target, true);
});

document.addEventListener("htmx:afterRequest", ({ detail }) => {
  const { elt } = detail.requestConfig;

  if (elt.matches("form")) {
    setSending(elt, false);
    returnFocus();
  }
});

document.addEventListener("htmx:afterSettle", ({ detail }) => {
  if (detail.target.id === "cores") {
    detail.target.lastElementChild.querySelector("input[type=text]").focus();
  }
});

window.addEventListener("pageswap", ({ viewTransition }) => viewTransition?.skipTransition());

window.addEventListener("pageshow", () => {
  for (const form of document.forms) {
    setSending(form, false);
  }
});
