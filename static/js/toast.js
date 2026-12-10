// 關閉畫面下方的成功提示（templates/includes/toast.html），5 秒後自動消失。
const toast = document.querySelector("[data-toast]");
if (toast) {
  toast.querySelector("button").addEventListener("click", () => toast.remove());
  setTimeout(() => toast.remove(), 5000);
}
