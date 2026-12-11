// Flowbite 的 Dropdown 開關時不會更新 aria-expanded，這裡補上，讓螢幕報讀器知道選單有沒有展開。
// Flowbite 在 load 事件才建立元件，所以也等到 load 之後再取。
window.addEventListener("load", () => {
  const menu = window.FlowbiteInstances?.getInstance("Dropdown", "user-menu");
  const button = document.getElementById("user-menu-button");
  if (!menu || !button) return;
  menu.updateOnShow(() => button.setAttribute("aria-expanded", "true"));
  menu.updateOnHide(() => button.setAttribute("aria-expanded", "false"));
});
