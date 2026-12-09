// 標記出貨前的確認對話框（Sprint 5 設計稿 10）。
const dialog = document.querySelector("#ship-modal");
if (dialog) {
  document.querySelector("[data-ship-open]").addEventListener("click", () => dialog.showModal());
  dialog.querySelectorAll("[data-ship-close]").forEach((button) => {
    button.addEventListener("click", () => dialog.close());
  });
}
