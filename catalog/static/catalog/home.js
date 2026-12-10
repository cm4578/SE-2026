const list = document.querySelector("[data-listings]");

async function loadMore(link) {
  const response = await fetch(link.href);
  if (!response.ok) throw new Error(`HTTP ${response.status}`);
  const page = new DOMParser().parseFromString(
    await response.text(),
    "text/html",
  );
  const shown = new Set(
    Array.from(list.children, (item) => item.dataset.listing),
  );
  // 下一頁包含前面已載入的刊登，只接上還沒顯示的，避免期間有新刊登時重複。
  const added = Array.from(
    page.querySelectorAll("[data-listings] > li"),
  ).filter((item) => !shown.has(item.dataset.listing));
  for (const item of added) {
    item.id = `listing-${list.children.length + 1}`;
    list.append(document.adoptNode(item));
  }
  const more = page.querySelector("[data-more]");
  const current = document.querySelector("[data-more]");
  if (more) current.replaceWith(document.adoptNode(more));
  else current.remove();
  // 重新整理後仍看得到已載入的刊登，和沒有 JS 時換頁的結果一樣。
  const url = new URL(link.href);
  history.replaceState(null, "", url.pathname + url.search);
  added[0]?.querySelector("a")?.focus();
}

document.addEventListener("click", (event) => {
  const link = event.target.closest("[data-load-more]");
  if (!list || !link) return;
  event.preventDefault();
  if (link.getAttribute("aria-disabled") === "true") return;
  link.setAttribute("aria-disabled", "true");
  // 失敗時保留已顯示的卡片，按鈕恢復可按，讓使用者重試。
  loadMore(link).catch(() => link.removeAttribute("aria-disabled"));
});
