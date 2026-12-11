// Flowbite 的 Modal 打開時不會把焦點移進對話框，這裡移到「返回」，關閉後再回到「標記出貨」按鈕。
// 先停在「返回」，避免按 Enter 就直接送出不能復原的操作。Flowbite 在 load 事件才建立元件，所以也等到 load 之後再取。
window.addEventListener("load", () => {
  const modal = window.FlowbiteInstances?.getInstance("Modal", "ship-modal");
  const opener = document.querySelector('[data-modal-toggle="ship-modal"]');
  const back = document.querySelector("[data-ship-modal-focus]");
  if (!modal || !opener || !back) return;
  modal.updateOnShow(() => back.focus());
  modal.updateOnHide(() => opener.focus());
});
