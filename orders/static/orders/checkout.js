// 收件資訊依物流方式顯示：超商取貨填取貨門市，宅配填收件地址（Sprint 5 設計稿 08）。
const form = document.querySelector("[data-checkout]");
if (form) {
  const showShippingFields = () => {
    const selected = form.querySelector('input[name="shipping"]:checked');
    form.querySelectorAll("[data-shipping-field]").forEach((field) => {
      field.hidden = field.dataset.shippingField !== selected?.value;
    });
  };
  form.querySelectorAll('input[name="shipping"]').forEach((radio) => {
    radio.addEventListener("change", showShippingFields);
  });
}
