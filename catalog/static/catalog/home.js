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
  // 重試時移除前一次錯誤；失敗不清空既有卡片，並恢復按鈕。
  document.querySelector("[data-home-load-error]")?.remove();
  loadMore(link).catch(() => {
    link.removeAttribute("aria-disabled");
    // 沿用刊登詳細頁的 toast 版型，搭配既有錯誤色彩與圖示。
    const toast = document.createElement("div");
    toast.dataset.homeLoadError = "";
    toast.className =
      "fixed inset-x-4 bottom-4 z-50 flex items-center gap-3 rounded-base border border-default bg-neutral-primary p-4 shadow-lg lg:inset-x-auto lg:bottom-6 lg:start-6 lg:w-80";
    toast.setAttribute("role", "alert");
    toast.innerHTML = `
      <span class="inline-flex size-8 shrink-0 items-center justify-center rounded-base bg-danger-soft text-fg-danger">
        <svg class="size-5" aria-hidden="true" xmlns="http://www.w3.org/2000/svg"
             width="24" height="24" fill="none" viewBox="0 0 24 24">
          <path stroke="currentColor" stroke-linecap="round" stroke-linejoin="round"
                stroke-width="2" d="M12 13V8m0 8h.01M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0Z" />
        </svg>
      </span>
      <p class="text-base font-medium text-heading">載入失敗，請再試一次。</p>
      <button type="button" aria-label="關閉提示"
              class="ms-auto inline-flex size-8 shrink-0 items-center justify-center rounded-base text-body hover:bg-neutral-tertiary focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand">
        <svg class="size-4" aria-hidden="true" xmlns="http://www.w3.org/2000/svg"
             width="24" height="24" fill="none" viewBox="0 0 24 24">
          <path stroke="currentColor" stroke-linecap="round" stroke-linejoin="round"
                stroke-width="2" d="M6 18 17.94 6M18 18 6.06 6" />
        </svg>
      </button>
    `;
    toast
      .querySelector("button")
      .addEventListener("click", () => toast.remove());
    document.body.append(toast);
    setTimeout(() => toast.remove(), 5000);
  });
});
