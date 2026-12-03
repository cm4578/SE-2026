const toast = document.querySelector("[data-toast]");
if (toast) {
  toast.querySelector("button").addEventListener("click", () => toast.remove());
  setTimeout(() => toast.remove(), 5000);
}

function setupImages(form, name) {
  const input = form.elements[name];
  const preview = document.getElementById(name + "-preview");
  const multiple = input.multiple;
  let files = [];
  let urls = [];
  function refresh(skipped = 0) {
    urls.forEach(url => URL.revokeObjectURL(url));
    urls = [];
    preview.replaceChildren();
    input.disabled = multiple && files.length >= 5;
    if (multiple) {
      document.getElementById("photo-limit-message").textContent = skipped
        ? `最多 5 張，已略過 ${skipped} 張` : "";
      document.getElementById("photo-picker-label").textContent = input.disabled
        ? "已選滿 5 張，移除後才能再加入" : "選擇照片";
    }
    files.forEach((file, index) => {
      const card = document.createElement("div");
      const image = document.createElement("img");
      const caption = multiple ? "第 " + (index + 1) + " 張" : "封面圖";
      image.alt = caption;
      image.className = "aspect-[3/4] w-full rounded-sm object-cover";
      image.src = URL.createObjectURL(file);
      urls.push(image.src);
      const remove = document.createElement("button");
      remove.type = "button";
      remove.textContent = "移除";
      remove.setAttribute("aria-label", "移除" + caption);
      remove.className = "min-h-11 px-2 text-fg-brand underline";
      remove.onclick = () => {
        files.splice(index, 1);
        refresh();
      };
      card.append(image, caption, remove);
      preview.append(card);
    });
  }
  input.addEventListener("change", () => {
    if (!input.files.length) return;
    const selected = multiple ? [...files, ...input.files] : [...input.files];
    files = selected.slice(0, multiple ? 5 : 1);
    input.value = "";
    refresh(selected.length - files.length);
  });
  return data => {
    data.delete(name);
    files.forEach(file => data.append(name, file));
  };
}

function setupPublish(form) {
  let publicationConfirmed = false;
  window.addEventListener("pageshow", event => {
    if (event.persisted && publicationConfirmed) window.location.reload();
  });
  const images = ["cover", "photos"].map(name => setupImages(form, name));
  const isbn = form.elements.isbn;
  const hint = document.getElementById("isbn-match");
  isbn.addEventListener("input", () => { hint.textContent = ""; });
  isbn.addEventListener("change", async () => {
    const value = isbn.value;
    if (!value) return;
    const url = new URL(form.dataset.matchUrl, location.origin);
    url.searchParams.set("isbn", value);
    try {
      const response = await fetch(url);
      const {title} = await response.json();
      if (isbn.value === value && title) {
        hint.textContent = "平台上已經有這個 ISBN 的書籍資料。發布後會沿用已存的書名、作者、出版社、版次、分類和封面。已存的書名：" + title;
      }
    } catch {
      // 送出時伺服器仍會重新比對。
    }
  });
  form.addEventListener("submit", async event => {
    event.preventDefault();
    const submit = form.querySelector('[type="submit"]');
    if (submit.disabled) return;
    submit.disabled = true;
    const summary = document.getElementById("summary");
    try {
      const data = new FormData(form);
      images.forEach(append => append(data));
      const response = await fetch(form.action, {
        method: "POST", body: data, headers: {Accept: "application/json"}
      });
      if (response.redirected) {
        location.assign(response.url);
        return;
      }
      if (response.ok && !response.headers.get("content-type")?.includes("application/json")) {
        location.reload();
        return;
      }
      const result = await response.json();
      if (response.ok) {
        publicationConfirmed = result.published === true;
        location.assign(result.url);
        return;
      }
      if (!result.errors) throw new Error();
      form.querySelectorAll('[id$="_error"]').forEach(node => {node.textContent = "";});
      form.querySelectorAll("[aria-invalid]").forEach(node => node.removeAttribute("aria-invalid"));
      const entries = Object.entries(result.errors);
      summary.textContent = "有 " + entries.length + " 個地方需要修正：";
      const list = document.createElement("ul");
      for (const [name, errors] of entries) {
        const errorId = "id_" + name + "_error";
        const fieldError = document.getElementById(errorId);
        if (fieldError) fieldError.textContent = errors.join(" ");
        form.querySelectorAll('[name="' + name + '"]').forEach(node => {
          node.setAttribute("aria-invalid", "true");
          node.setAttribute("aria-errormessage", errorId);
        });
        for (const error of errors) {
          const item = document.createElement("li");
          item.textContent = result.labels[name] + "：" + error;
          list.append(item);
        }
      }
      summary.append(list);
    } catch {
      summary.textContent = "無法確認發布結果，請檢查網路連線。";
    } finally {
      submit.disabled = false;
    }
    summary.hidden = false;
    summary.focus();
  });
}
const publishForm = document.getElementById("publish");
if (publishForm) setupPublish(publishForm);
