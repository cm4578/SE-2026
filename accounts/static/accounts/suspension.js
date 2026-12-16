(() => {
  const form = document.getElementById("user_form");
  const link = document.getElementById("suspension-link");
  const note = document.getElementById("suspension-note");
  const url = link.href;
  const fields = form.querySelectorAll(
    "input[name]:not([type=submit]):not([type=hidden])",
  );

  // Django 的群組與權限選單會隱藏篩選掉的選項，須比較完整清單。
  const selects = [...form.querySelectorAll("select[multiple]")].map(
    (select) => ({
      select,
      id: select.id + "_to",
      initial: new Set(
        [...select.selectedOptions].map((option) => option.value),
      ),
    }),
  );

  function changed() {
    if (form.querySelector(".errornote")) return true;
    for (const field of fields) {
      if (
        field.type === "checkbox"
          ? field.checked !== field.defaultChecked
          : field.value !== field.defaultValue
      ) {
        return true;
      }
    }
    return selects.some(({ select, id, initial }) => {
      const chosen = window.SelectBox?.cache[id] ?? [...select.selectedOptions];
      return (
        chosen.length !== initial.size ||
        chosen.some(({ value }) => !initial.has(value))
      );
    });
  }

  function update() {
    const dirty = changed();
    note.hidden = !dirty;
    if (dirty) {
      link.setAttribute("aria-disabled", "true");
      link.removeAttribute("href");
    } else {
      link.removeAttribute("aria-disabled");
      link.href = url;
    }
  }

  // 日期捷徑填值後會聚焦欄位，雙欄選單則透過滑鼠或鍵盤搬移選項。
  for (const event of [
    "input",
    "change",
    "focusin",
    "click",
    "dblclick",
    "keyup",
  ]) {
    form.addEventListener(event, update);
  }
  window.addEventListener("pageshow", update);
  update();
})();
