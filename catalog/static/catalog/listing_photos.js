for (const gallery of document.querySelectorAll("[data-gallery]")) {
  const track = gallery.querySelector("[data-track]");
  if (!track) continue;
  const thumbs = Array.from(gallery.querySelectorAll("[data-thumb]"));
  const steps = gallery.querySelectorAll("[data-step]");
  const counter = gallery.querySelector("[data-index]");
  const current = () => Math.round(track.scrollLeft / track.clientWidth);
  const show = (index) => track.scrollTo({ left: track.clientWidth * index });
  function update() {
    const index = current();
    counter.textContent = index + 1;
    thumbs.forEach((thumb, i) => thumb.setAttribute("aria-current", i === index));
    for (const button of steps) {
      const target = index + Number(button.dataset.step);
      button.disabled = target < 0 || target >= thumbs.length;
    }
  }
  thumbs.forEach((thumb, index) => thumb.addEventListener("click", () => show(index)));
  for (const button of steps) {
    button.addEventListener("click", () => show(current() + Number(button.dataset.step)));
  }
  track.addEventListener("scroll", update, { passive: true });
  new ResizeObserver(update).observe(track);
}
