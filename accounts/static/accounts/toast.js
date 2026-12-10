const toast = document.querySelector("[data-toast]");
if (toast) {
  toast.querySelector("button").addEventListener("click", () => toast.remove());
  setTimeout(() => toast.remove(), 5000);
}
