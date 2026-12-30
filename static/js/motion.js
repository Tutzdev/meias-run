const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)");

const STRETCH = [
  { fontStretch: "50%" },
  { fontStretch: "150%", offset: 0.45 },
  { fontStretch: "90%", offset: 0.75 },
  { fontStretch: "110%" },
];

export function stretch(element) {
  if (reducedMotion.matches || !element.animate) {
    return;
  }

  element.animate(STRETCH, { duration: 620, easing: "cubic-bezier(0.22, 1, 0.36, 1)" });
}

export function carrySockAcrossPages(transition, otherUrl) {
  const card = [...document.querySelectorAll(".peca")].find((link) => link.href === otherUrl);
  const picture = card?.querySelector(".peca-palco > *");

  if (!transition || !picture) {
    return;
  }

  picture.style.viewTransitionName = "meia";
  transition.finished.finally(() => {
    picture.style.viewTransitionName = "";
  });
}
