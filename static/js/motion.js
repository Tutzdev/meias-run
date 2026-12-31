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
