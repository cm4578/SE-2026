// 密碼欄右側的眼睛圖示：切換顯示或隱藏密碼（PO 決定 Q75）。
// 圖示依 aria-pressed 切換，見 templates/includes/form_field.html。
document.addEventListener("click", (event) => {
  const button = event.target.closest("[data-password-toggle]");
  if (!button) return;
  const input = document.getElementById(button.getAttribute("aria-controls"));
  const show = input.type === "password";
  input.type = show ? "text" : "password";
  button.setAttribute("aria-pressed", String(show));
  button.setAttribute("aria-label", show ? "隱藏密碼" : "顯示密碼");
});
