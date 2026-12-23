// 設計稿 02 發布刊登用到的 Flowbite 線條圖示。
const ICON_PATHS = {
  error: "M12 13V8m0 8h.01M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0Z",
  info: "M10 11h2v5m-2 0h4m-2.592-8.5h.01M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0Z",
  close: "M6 18 17.94 6M18 18 6.06 6",
};
// 邊框的 class：[一般, 錯誤]。錯誤時紅框（設計稿 02 錯誤狀態）。
const CONTROL_FRAME = [
  "border-default-medium focus:border-brand focus:ring-1 focus:ring-brand",
  "border-danger ring-1 ring-danger focus:border-danger focus:ring-danger",
];
const OPTION_FRAME = ["border-default", "border-danger ring-1 ring-danger"];
const PICKER_FRAME = ["border-default-strong", "border-danger ring-1 ring-danger"];
const COVER_FRAME = ["border-default-medium", "border-danger ring-1 ring-danger"];

function element(tag, className, ...children) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  node.append(...children);
  return node;
}

function icon(name, className) {
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  const path = document.createElementNS(svg.namespaceURI, "path");
  const attributes = {
    class: className, "aria-hidden": "true", width: "24", height: "24", fill: "none", viewBox: "0 0 24 24",
  };
  Object.entries(attributes).forEach(([key, value]) => svg.setAttribute(key, value));
  const stroke = {
    stroke: "currentColor", "stroke-linecap": "round", "stroke-linejoin": "round", "stroke-width": "2",
    d: ICON_PATHS[name],
  };
  Object.entries(stroke).forEach(([key, value]) => path.setAttribute(key, value));
  svg.append(path);
  return svg;
}

function setFrame(node, [valid, invalid], isInvalid) {
  node.classList.remove(...(isInvalid ? valid : invalid).split(" "));
  node.classList.add(...(isInvalid ? invalid : valid).split(" "));
}

function showIsbnNotice(region, heading, text, ...extra) {
  region.replaceChildren(element(
    "div",
    "flex items-start gap-3 rounded-base p-4 bg-neutral-tertiary text-heading mt-3",
    icon("info", "mt-1 size-4 shrink-0"),
    element(
      "div",
      "min-w-0 flex-1 text-base text-pretty wrap-anywhere",
      element("p", "font-medium", heading),
      element("p", "mt-1", text),
      ...extra,
    ),
  ));
}

// ISBN 和平台上已有的書籍資料相同時的提示（設計稿 02 ISBN 已有書籍資料）。
function showIsbnMatch(region, {title, cover}) {
  showIsbnNotice(
    region,
    "平台上已經有這個 ISBN 的書籍資料",
    "發布後會沿用已存的書名、作者、出版社、版次、分類和封面，你在這一區填的內容不會用到。",
    element("p", "mt-2 text-sm text-body", "已存的書名：" + title),
    ...(cover ? [Object.assign(element("img", "mt-2 h-24 w-18 rounded-xs object-cover"), {
      src: cover, alt: "封面圖預覽",
    })] : []),
  );
}

// ISBN 有效但平台上查不到書目時的提示。
function showIsbnMiss(region) {
  showIsbnNotice(
    region,
    "平台上還沒有這個 ISBN 的書籍資料",
    "請在這一區填寫書名、分類等資料。這些資料發布後不能修改，之後有人輸入同一個 ISBN 時也會沿用。",
  );
}

function describe(node, id, add, first) {
  const ids = (node.getAttribute("aria-describedby") || "").split(" ").filter(token => token && token !== id);
  if (add) ids[first ? "unshift" : "push"](id);
  if (ids.length) node.setAttribute("aria-describedby", ids.join(" "));
  else node.removeAttribute("aria-describedby");
}

// 欄位錯誤：輸入框紅框、aria-invalid，aria-describedby 依設計稿把錯誤說明排在提示前面；
// 選項群組把錯誤說明接在提示後面，紅框加在每個選項上。
function setInvalid(name, invalid) {
  const node = document.getElementById("id_" + name);
  if (!node) return;
  const errorId = node.id + "_error";
  if (node.tagName === "FIELDSET") {
    describe(node, errorId, invalid, false);
    node.querySelectorAll("label").forEach(label => setFrame(label, OPTION_FRAME, invalid));
    return;
  }
  describe(node, errorId, invalid, true);
  if (invalid) node.setAttribute("aria-invalid", "true");
  else node.removeAttribute("aria-invalid");
  const card = name === "cover" && document.getElementById("cover-preview").firstElementChild;
  if (name === "photos") setFrame(node.closest("label"), PICKER_FRAME, invalid);
  else if (card) setFrame(card, COVER_FRAME, invalid);
  else setFrame(node, CONTROL_FRAME, invalid);
}

// 摘要與照片共用目前的編號，連結則固定指向同一個檔案的移除按鈕。
function showPhotoError(index, message) {
  const captionText = "第 " + (index + 1) + " 張：";
  const item = document.getElementById("photos-preview").children[index];
  const [tile, caption] = item.children;
  const error = element(
    "p",
    "mt-2 text-sm text-fg-danger",
    element("span", "flex items-center gap-1", icon("error", "size-3.5 shrink-0"), captionText),
    element("span", "block", message),
  );
  const remove = tile.querySelector("button");
  error.id = remove.id + "-error";
  remove.setAttribute("aria-describedby", error.id);
  caption.hidden = true;
  caption.after(error);
  setFrame(tile, OPTION_FRAME, true);
  return {target: remove, message: captionText + message};
}

function clearErrors(form) {
  form.querySelectorAll('[id$="_error"]').forEach(node => {
    node.hidden = true;
    node.lastElementChild.replaceChildren();
    setInvalid(node.id.slice(3, -6), false);
  });
  document.querySelectorAll('#photos-preview [id$="-error"]').forEach(node => {
    node.parentElement.querySelector("button").removeAttribute("aria-describedby");
    node.previousElementSibling.hidden = false;
    setFrame(node.parentElement.firstElementChild, OPTION_FRAME, false);
    node.remove();
  });
}

function showErrors(summary, errors, submittedPhotoIds, currentPhotos) {
  const list = element("ul", "mt-2 list-disc space-y-1 ps-4");
  let fieldCount = 0;
  for (const [name, messages] of Object.entries(errors)) {
    const target = document.getElementById("id_" + name);
    const fieldMessages = [];
    const links = [];
    for (const message of messages) {
      if (name === "photos") {
        const match = /^第 (\d+) 張：(.+)$/s.exec(message);
        if (match) {
          const id = submittedPhotoIds[Number(match[1]) - 1];
          const index = currentPhotos.findIndex(photo => photo.id === id);
          if (index >= 0) links.push(showPhotoError(index, match[2]));
          continue;
        }
        // 張數已符合限制時，先前的數量錯誤已解除。
        if (currentPhotos.length >= 1 && currentPhotos.length <= 5) continue;
      }
      fieldMessages.push(message);
      links.push({target, message});
    }
    if (!links.length) continue;
    fieldCount++;
    const fieldError = document.getElementById("id_" + name + "_error");
    if (fieldError && fieldMessages.length) {
      fieldError.lastElementChild.replaceChildren(...fieldMessages.map(message => element("span", "block", message)));
      fieldError.hidden = false;
      setInvalid(name, true);
    }
    for (const {target, message} of links) {
      const link = element(
        "a",
        "rounded-xs underline underline-offset-4 hover:no-underline focus-visible:outline-2 " +
          "focus-visible:outline-offset-2 focus-visible:outline-brand",
        message,
      );
      if (target) link.href = "#" + target.id;
      list.append(element("li", "", target ? link : message));
    }
  }
  showSummary(summary, fieldCount, list);
}

function showSummary(summary, fieldCount, list) {
  summary.hidden = fieldCount === 0;
  summary.replaceChildren(
    icon("error", "mt-1 size-4 shrink-0"),
    element(
      "div",
      "min-w-0 flex-1 text-base text-pretty",
      element("p", "font-medium", "有 " + fieldCount + " 個地方需要修正："),
      list,
    ),
  );
}

function showFailure(summary, message) {
  summary.hidden = false;
  summary.replaceChildren(
    icon("error", "mt-1 size-4 shrink-0"),
    element("div", "min-w-0 flex-1 text-base text-pretty", element("p", "", message)),
  );
}

function photoTile(id, index, image, onRemove) {
  const caption = "第 " + (index + 1) + " 張";
  const remove = element(
    "button",
    "group absolute end-0 top-0 inline-flex size-11 items-center justify-center rounded-base " +
      "focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand",
    element(
      "span",
      "inline-flex size-8 items-center justify-center rounded-base border border-default bg-neutral-primary " +
        "text-heading group-hover:bg-neutral-tertiary transition-colors duration-150 motion-reduce:transition-none",
      icon("close", "size-4"),
    ),
  );
  remove.id = "remove-photo-" + id;
  remove.type = "button";
  remove.setAttribute("aria-label", "移除" + caption);
  remove.addEventListener("click", onRemove);
  const tile = element(
    "div",
    "relative aspect-[3/4] w-full overflow-hidden rounded-xs border border-default bg-neutral-tertiary",
    image,
    remove,
  );
  return element("li", "", tile, element("p", "mt-2 text-sm text-body", caption));
}

function showPhotos(input, preview, items, skipped, image, remove) {
  input.disabled = items.length >= 5;
  document.getElementById("photo-limit-message").textContent = skipped
    ? `最多 5 張，已略過 ${skipped} 張` : "";
  document.getElementById("photo-picker-label").textContent = input.disabled
    ? "已選滿 5 張，移除後才能再加入" : "選擇照片";
  preview.hidden = !items.length;
  preview.replaceChildren(...items.map(({id, file, src}, index) => {
    const photo = image(file, "第 " + (index + 1) + " 張", "size-full object-cover", src);
    return photoTile(id, index, photo, () => remove(index));
  }));
}

function showCover(input, preview, items, inputClass, image, clear) {
  const invalid = input.getAttribute("aria-invalid") === "true";
  if (!items.length) {
    preview.replaceChildren();
    preview.before(input);
    input.className = inputClass;
    setFrame(input, CONTROL_FRAME, invalid);
    return;
  }
  const [{file}] = items;
  input.className = "sr-only";
  const change = element(
    "label",
    "cursor-pointer rounded-xs text-base font-medium text-fg-brand underline-offset-4 hover:underline " +
      "has-focus-visible:outline-2 has-focus-visible:outline-brand",
    "更換",
    input,
  );
  change.htmlFor = input.id;
  const remove = element(
    "button",
    "rounded-xs font-medium text-fg-brand underline-offset-4 hover:underline focus-visible:outline-2 " +
      "focus-visible:outline-offset-2 focus-visible:outline-brand text-base",
    "移除",
  );
  remove.type = "button";
  remove.setAttribute("aria-label", "移除封面圖");
  remove.addEventListener("click", clear);
  // 檔案大小以 0.1 MB 為單位無條件進位，超過 5 MB 的檔案不會顯示成 5.0 MB。
  const size = (Math.ceil(file.size / 104857.6) / 10).toFixed(1) + " MB";
  const card = element(
    "div",
    "flex items-center gap-4 rounded-base border border-default-medium p-3",
    image(file, "封面圖預覽", "h-24 w-18 shrink-0 rounded-xs border border-default object-cover"),
    element(
      "div",
      "min-w-0 flex-1",
      element("p", "truncate text-base text-body", file.name),
      element("p", "text-sm text-body-subtle tabular-nums", size),
      element("div", "mt-2 flex gap-4", change, remove),
    ),
  );
  setFrame(card, COVER_FRAME, invalid);
  preview.replaceChildren(card);
}

function markRemoved(form, id) {
  const removed = element("input");
  removed.type = "hidden";
  removed.name = "remove_photos";
  removed.value = id;
  form.append(removed);
}

function savedPhotos(form, nodes) {
  const kept = [];
  for (const node of nodes) {
    const id = node.dataset.photoId;
    if (node.querySelector('input[name="remove_photos"]:checked')) markRemoved(form, id);
    else kept.push({id: "saved-" + id, savedId: id, src: node.querySelector("img").src});
  }
  return kept;
}

function setupImages(form, name, onPhotosChanged) {
  const input = form.elements[name];
  const multiple = input.multiple;
  const preview = document.getElementById(name + "-preview");
  const inputClass = input.className;
  let nextId = 1;
  const saved = preview.querySelectorAll("[data-photo-id]");
  let items = savedPhotos(form, saved);
  let urls = [];
  function image(file, alt, className, src) {
    const node = element("img", className);
    node.alt = alt;
    node.src = src || URL.createObjectURL(file);
    if (!src) urls.push(node.src);
    return node;
  }
  function refresh(skipped = 0) {
    urls.forEach(url => URL.revokeObjectURL(url));
    urls = [];
    if (multiple) {
      showPhotos(input, preview, items, skipped, image, remove);
      onPhotosChanged();
    } else showCover(input, preview, items, inputClass, image, () => remove(0));
  }
  function remove(index) {
    const [item] = items.splice(index, 1);
    if (item.savedId) markRemoved(form, item.savedId);
    refresh();
    input.focus();
  }
  if (saved.length) refresh();
  input.addEventListener("change", () => {
    if (!input.files.length) return;
    const focused = document.activeElement === input;
    const added = Array.from(input.files, file => ({id: nextId++, file}));
    const selected = multiple ? [...items, ...added] : added;
    items = selected.slice(0, multiple ? 5 : 1);
    input.value = "";
    refresh(selected.length - items.length);
    if (focused) input.focus();
  });
  return () => items.slice();
}

function setupIsbn(form, clearSubmitError) {
  const isbn = form.elements.isbn;
  const hint = document.getElementById("isbn-match");
  const error = document.getElementById("id_isbn_error");
  const fields = ["title", "category", "author", "publisher", "edition"].map(name => form.elements[name]);
  const draft = new Map();
  let revision = 0;
  isbn.addEventListener("input", () => {
    revision++;
    hint.replaceChildren();
    error.hidden = true;
    error.lastElementChild.textContent = "";
    setInvalid("isbn", false);
    clearSubmitError();
    for (const [field, value] of draft) field.value = value;
    draft.clear();
  });
  isbn.addEventListener("change", async () => {
    const value = isbn.value;
    if (!value.trim()) return;
    const current = revision;
    const before = new Map(fields.map(field => [field, field.value]));
    const url = new URL(form.dataset.matchUrl, location.origin);
    url.searchParams.set("isbn", value);
    try {
      const response = await fetch(url);
      const book = await response.json();
      if (!response.ok || current !== revision || isbn.value !== value) return;
      if (book.error) {
        error.lastElementChild.textContent = book.error;
        error.hidden = false;
        setInvalid("isbn", true);
      } else if (book.title) {
        for (const field of fields) {
          // 查詢期間手填的值也屬於草稿，不用回應覆蓋。
          draft.set(field, field.value);
          if (field.value === before.get(field)) field.value = book[field.name];
        }
        showIsbnMatch(hint, book);
      } else {
        showIsbnMiss(hint);
      }
    } catch {
      // 送出時伺服器仍會重新比對。
    }
  });
}

function submitListing(form, photos, covers) {
  const data = new FormData(form);
  data.delete("photos");
  for (const {file} of photos) if (file) data.append("photos", file);
  data.delete("cover");
  covers.forEach(({file}) => data.append("cover", file));
  return fetch(form.action, {
    method: "POST", body: data, headers: {Accept: "application/json"}
  });
}

function validErrors(errors) {
  if (!errors || typeof errors !== "object" || Array.isArray(errors)) return false;
  const fields = Object.values(errors);
  return fields.length > 0 && fields.every(messages =>
    Array.isArray(messages) && messages.length > 0 && messages.every(message => typeof message === "string")
  );
}

async function listingResult(response, editing) {
  if (response.redirected) return {url: response.url};
  if (response.ok && !response.headers.get("content-type")?.includes("application/json")) {
    return {reload: true};
  }
  if (response.status === 403) {
    return {failure: editing ? "頁面已過期，請重新整理頁面後再儲存。" : "頁面已過期，請重新整理頁面後再發布。"};
  }
  if (response.ok || response.status === 422) {
    const result = await response.json();
    if (response.ok && result?.url) return {url: result.url, published: result.published === true};
    if (!response.ok && validErrors(result?.errors)) return {errors: result.errors};
  }
  throw new Error("伺服器回應格式錯誤");
}

// 錯誤都因為送出後改了 ISBN 或照片而清掉時，仍要讓賣家知道這次沒有發布。
function resubmitMessage(editing, isbnChanged) {
  if (isbnChanged) return "ISBN 已變更，這次沒有發布，請再送出一次。";
  return editing ? "照片已變更，這次沒有儲存，請再送出一次。" : "照片已變更，這次沒有發布，請再送出一次。";
}

function restoreSubmit(submit) {
  window.addEventListener("pageshow", event => {
    if (!event.persisted) return;
    // 從上一頁的快取回到表單時，送出按鈕可能還是停用的。
    if (submit.dataset.saved) window.location.reload();
    else submit.disabled = false;
  });
}

function setupPublish(form) {
  const submit = form.querySelector('[type="submit"]');
  restoreSubmit(submit);
  const summary = document.getElementById("summary");
  let errors = null;
  let submitted;
  function refreshErrors() {
    if (!errors) return;
    if (submitted.isbn !== form.elements.isbn?.value) delete errors.isbn;
    clearErrors(form);
    showErrors(summary, errors, submitted.photoIds, getPhotos());
  }
  const editing = !form.elements.isbn;
  if (!editing) setupIsbn(form, () => errors?.isbn && refreshErrors());
  const getCover = editing ? () => [] : setupImages(form, "cover");
  const getPhotos = setupImages(form, "photos", refreshErrors);
  form.addEventListener("submit", async event => {
    event.preventDefault();
    if (submit.disabled) return;
    submit.disabled = true;
    errors = null;
    summary.hidden = true;
    clearErrors(form);
    let failure = editing ? "無法確認儲存結果，請檢查網路連線。" : "無法確認發布結果，請檢查網路連線。";
    try {
      const photos = getPhotos();
      submitted = {isbn: form.elements.isbn?.value, photoIds: photos.map(photo => photo.id)};
      const response = await submitListing(form, photos, getCover());
      failure = "伺服器發生錯誤，請稍後再試一次。";
      const result = await listingResult(response, editing);
      if (result.reload) return location.reload();
      if (result.url) {
        if (editing || result.published) submit.dataset.saved = "true";
        return location.assign(result.url);
      }
      errors = result.errors;
      if (result.failure) showFailure(summary, result.failure);
      else refreshErrors();
      if (summary.hidden) {
        errors = null;
        showFailure(summary, resubmitMessage(editing, submitted.isbn !== form.elements.isbn?.value));
      }
    } catch {
      showFailure(summary, failure);
    }
    submit.disabled = false;
    if (!summary.hidden) summary.focus();
  });
}

const publishForm = document.getElementById("publish");
if (publishForm) setupPublish(publishForm);
