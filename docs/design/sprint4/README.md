# Sprint 4 設計稿

本資料夾是 Sprint 4（#11、#12、#15、#18）的網頁設計稿，給開發者和 AI agent 照著實作。

- 來源：Claude 設計畫布「二手書交易平台 Sprint 4 設計稿」（https://claude.ai/artifact/Fr5Nyxmkhxwx6HVkehZSFV，目前只有擁有者能開）
- 匯出時間：2026-12-02，畫布版本 `1796194172-d58a`
- 畫布之後若有修改，要重新匯出本資料夾，否則會照舊版實作。

## 怎麼用

1. **畫面以 `screens/` 為準。** 每個畫面框有一個 HTML 檔和一張同名截圖。HTML 用的是 Flowbite 4 的元件結構和 Tailwind CSS 4 的 class，可以直接搬進 Django 樣板；截圖用來對照外觀。色彩、字體、版面、元件和文字的規則寫在 [`style-guide.md`](style-guide.md)。
2. **手機版和桌面版要合成一份響應式樣板。** 設計稿每個寬度各畫一份（手機 375 px、桌面 1280 px），所以 HTML 裡沒有 `md:`、`lg:` 前綴。實作時以手機版為基礎，桌面版的差異一律加上 `lg:` 前綴，導覽列也一樣：寬度 1024 px 以上才展開，以下收成漢堡選單。不要混用 `md:`，否則 768–1023 px 會出現桌面版導覽列配手機版內容。內容區最寬 1024 px（`max-w-5xl`），手機版左右留 16 px（`px-4`）。
3. **主題只改 `frontend/input.css`。** 用 `assets/frontend-input.css` 整個取代它：前兩行載入思源黑體和思源宋體，後面是依風格指導覆寫的 Flowbite 主題變數。樣板裡不要另外寫色碼。
   字型從自己的網站提供，不連到 Google Fonts。取代之前先做兩件事，否則建置會失敗：
   - 安裝字型套件：`npm install --save-exact @fontsource-variable/noto-sans-tc@5.3.1 @fontsource-variable/noto-serif-tc@5.3.1`。
   - 建置時把兩個套件 `files/` 裡的字型檔複製到 `static/css/files/`，做法同 `scripts/copy-flowbite.mjs`，並把 `/static/css/files/` 加進 `.gitignore`。Tailwind 會把字型的 CSS 併進 `static/css/app.css`，但不會改寫裡面的 `url(./files/...)`，所以字型檔要放在 `app.css` 旁邊。
4. **`templates/base.html` 要調整結構。** 目前整頁包在 `<main class="mx-auto max-w-5xl px-6 py-12">` 裡；設計稿是整條的導覽列在最上面，下面是 Email 未驗證提示列（需要時才出現），再下面才是內容區。
5. **網站圖示：** 把 `assets/favicon.svg`、`assets/nav-icon.svg` 和 `assets/apple-touch-icon.png` 放進 `static/`，並在 `base.html` 加上 `<link rel="icon">` 和 `<link rel="apple-touch-icon">`。
   畫面 HTML 裡導覽列的圖示是內嵌 SVG，寫死了 `fill="#1E5546"`，實作時不要照抄，改用圖示檔：導覽列用 `<img src="{% static 'nav-icon.svg' %}" alt="" width="32" height="32">`。`nav-icon.svg` 和 `favicon.svg` 是同一個圖形，只是顏色相反、四角有 6 px 圓角；導覽列是書衣綠底，直接放 `favicon.svg` 會看不出圖示的白底。
6. `assets/design-preview.css` 和 `screens/*.html` 開頭的 Google Fonts 連結，只是讓畫面能直接用瀏覽器開啟預覽，不要放進專案。
7. 書名、賣家暱稱、價格、Email 等範例資料都是虛構的；`href="#"` 是佔位，實作時換成 Django 的 `{% url %}`。

## 畫面清單

共 47 個畫面框。檔名開頭的數字是畫面編號：00 共用、01 首頁、02 發布刊登 #15、03 刊登詳細頁 #18、04 註冊 #11、05 驗證信已寄出 #11、06 驗證結果 #11、07 登入 #12、99 風格樣張。

01–03 每個狀態都有桌面版和手機版。04–07 每頁只畫一張桌面版當代表（註冊空白表單、驗證信已寄出、驗證成功、登入空白表單），其他狀態的桌面版用同一個版面，只換訊息。

| 檔名 | 畫面 | 狀態 | 寬度 |
|---|---|---|---|
| [`00-nav-guest`](screens/00-nav-guest.html) | 00 導覽列 | 訪客 | 375 px |
| [`00-nav-unverified`](screens/00-nav-unverified.html) | 00 導覽列 | 已登入、Email 尚未驗證 | 375 px |
| [`00-nav-verified`](screens/00-nav-verified.html) | 00 導覽列 | 已登入、Email 已驗證 | 375 px |
| [`00-messages`](screens/00-messages.html) | 00 訊息 | toast、成功、錯誤、資訊、表單錯誤 | 375 px |
| [`00-icon`](screens/00-icon.html) | 00 網站圖示 | logo icon | 1280 px |
| [`01-home-desktop`](screens/01-home-desktop.html) | 01 首頁 | 有刊登（桌面） | 1280 px |
| [`01-home-mobile`](screens/01-home-mobile.html) | 01 首頁 | 有刊登（手機） | 375 px |
| [`01-home-empty-desktop`](screens/01-home-empty-desktop.html) | 01 首頁 | 沒有刊登（桌面） | 1280 px |
| [`01-home-empty-mobile`](screens/01-home-empty-mobile.html) | 01 首頁 | 沒有刊登（手機） | 375 px |
| [`02-publish-blank-desktop`](screens/02-publish-blank-desktop.html) | 02 發布刊登 #15 | 空白表單（桌面） | 1280 px |
| [`02-publish-blank-mobile`](screens/02-publish-blank-mobile.html) | 02 發布刊登 #15 | 空白表單（手機） | 375 px |
| [`02-publish-error-desktop`](screens/02-publish-error-desktop.html) | 02 發布刊登 #15 | 錯誤狀態（桌面） | 1280 px |
| [`02-publish-error-mobile`](screens/02-publish-error-mobile.html) | 02 發布刊登 #15 | 錯誤狀態（手機） | 375 px |
| [`02-publish-unverified-desktop`](screens/02-publish-unverified-desktop.html) | 02 發布刊登 #15 | Email 未驗證（桌面） | 1280 px |
| [`02-publish-unverified-mobile`](screens/02-publish-unverified-mobile.html) | 02 發布刊登 #15 | Email 未驗證（手機） | 375 px |
| [`02-publish-isbn-desktop`](screens/02-publish-isbn-desktop.html) | 02 發布刊登 #15 | ISBN 已有書籍資料（桌面） | 1280 px |
| [`02-publish-isbn-mobile`](screens/02-publish-isbn-mobile.html) | 02 發布刊登 #15 | ISBN 已有書籍資料（手機） | 375 px |
| [`03-listing-buyer-desktop`](screens/03-listing-buyer-desktop.html) | 03 刊登詳細頁 #18 | 訪客或其他使用者（桌面） | 1280 px |
| [`03-listing-buyer-mobile`](screens/03-listing-buyer-mobile.html) | 03 刊登詳細頁 #18 | 訪客或其他使用者（手機） | 375 px |
| [`03-listing-owner-desktop`](screens/03-listing-owner-desktop.html) | 03 刊登詳細頁 #18 | 賣家本人（桌面） | 1280 px |
| [`03-listing-owner-mobile`](screens/03-listing-owner-mobile.html) | 03 刊登詳細頁 #18 | 賣家本人（手機） | 375 px |
| [`03-listing-unavailable-desktop`](screens/03-listing-unavailable-desktop.html) | 03 刊登詳細頁 #18 | 不在上架中（桌面） | 1280 px |
| [`03-listing-unavailable-mobile`](screens/03-listing-unavailable-mobile.html) | 03 刊登詳細頁 #18 | 不在上架中（手機） | 375 px |
| [`03-listing-unverified-desktop`](screens/03-listing-unverified-desktop.html) | 03 刊登詳細頁 #18 | Email 未驗證的使用者（桌面） | 1280 px |
| [`03-listing-unverified-mobile`](screens/03-listing-unverified-mobile.html) | 03 刊登詳細頁 #18 | Email 未驗證的使用者（手機） | 375 px |
| [`03-listing-published-desktop`](screens/03-listing-published-desktop.html) | 03 刊登詳細頁 #18 | 剛發布完成（桌面第一屏） | 1280 px |
| [`03-listing-published-mobile`](screens/03-listing-published-mobile.html) | 03 刊登詳細頁 #18 | 剛發布完成（手機第一屏） | 375 px |
| [`04-register-blank-desktop`](screens/04-register-blank-desktop.html) | 04 註冊 #11 | 空白表單（桌面） | 1280 px |
| [`04-register-blank-mobile`](screens/04-register-blank-mobile.html) | 04 註冊 #11 | 空白表單（手機） | 375 px |
| [`04-register-error-mobile`](screens/04-register-error-mobile.html) | 04 註冊 #11 | 錯誤狀態（手機） | 375 px |
| [`05-verify-sent-desktop`](screens/05-verify-sent-desktop.html) | 05 驗證信已寄出 #11 | 已寄出（桌面） | 1280 px |
| [`05-verify-sent-mobile`](screens/05-verify-sent-mobile.html) | 05 驗證信已寄出 #11 | 已寄出（手機） | 375 px |
| [`05-verify-resent-mobile`](screens/05-verify-resent-mobile.html) | 05 驗證信已寄出 #11 | 重寄後（手機） | 375 px |
| [`06-verify-result-success-desktop`](screens/06-verify-result-success-desktop.html) | 06 驗證結果 #11 | 成功（桌面） | 1280 px |
| [`06-verify-result-success-mobile`](screens/06-verify-result-success-mobile.html) | 06 驗證結果 #11 | 成功（手機） | 375 px |
| [`06-verify-result-used-mobile`](screens/06-verify-result-used-mobile.html) | 06 驗證結果 #11 | 連結已使用過（手機） | 375 px |
| [`06-verify-result-expired-in-mobile`](screens/06-verify-result-expired-in-mobile.html) | 06 驗證結果 #11 | 連結已逾期（已登入、手機） | 375 px |
| [`06-verify-result-expired-out-mobile`](screens/06-verify-result-expired-out-mobile.html) | 06 驗證結果 #11 | 連結已逾期（未登入、手機） | 375 px |
| [`06-verify-result-replaced-in-mobile`](screens/06-verify-result-replaced-in-mobile.html) | 06 驗證結果 #11 | 連結已被新連結取代（已登入、手機） | 375 px |
| [`06-verify-result-replaced-out-mobile`](screens/06-verify-result-replaced-out-mobile.html) | 06 驗證結果 #11 | 連結已被新連結取代（未登入、手機） | 375 px |
| [`06-verify-result-invalid-in-mobile`](screens/06-verify-result-invalid-in-mobile.html) | 06 驗證結果 #11 | 連結無效（已登入、手機） | 375 px |
| [`06-verify-result-invalid-out-mobile`](screens/06-verify-result-invalid-out-mobile.html) | 06 驗證結果 #11 | 連結無效（未登入、手機） | 375 px |
| [`06-verify-result-verified-link-mobile`](screens/06-verify-result-verified-link-mobile.html) | 06 驗證結果 #11 | 已驗證的人打開失效連結（手機） | 375 px |
| [`07-login-blank-desktop`](screens/07-login-blank-desktop.html) | 07 登入 #12 | 空白表單（桌面） | 1280 px |
| [`07-login-blank-mobile`](screens/07-login-blank-mobile.html) | 07 登入 #12 | 空白表單（手機） | 375 px |
| [`07-login-error-mobile`](screens/07-login-error-mobile.html) | 07 登入 #12 | 錯誤狀態（手機） | 375 px |
| [`99-style-guide`](screens/99-style-guide.html) | 99 風格樣張 | — | 1280 px |

## 已定案的規則

需求面的決定記在 Wiki「PO 決定」，以 Wiki 為準：

| 題目 | 內容 |
|---|---|
| [Q72](https://github.com/cm4578/SE-2026/wiki/PO-%E6%B1%BA%E5%AE%9A#q72-首頁列出最新刊登) | 首頁列出最新刊登 |
| [Q73](https://github.com/cm4578/SE-2026/wiki/PO-%E6%B1%BA%E5%AE%9A#q73-刊登詳細頁的資訊與下單按鈕) | 刊登詳細頁的資訊與下單按鈕 |
| [Q74](https://github.com/cm4578/SE-2026/wiki/PO-%E6%B1%BA%E5%AE%9A#q74-email-驗證失敗的說明) | Email 驗證失敗的說明 |
| [Q75](https://github.com/cm4578/SE-2026/wiki/PO-%E6%B1%BA%E5%AE%9A#q75-註冊登入與登出) | 註冊、登入與登出 |
| [Q76](https://github.com/cm4578/SE-2026/wiki/PO-%E6%B1%BA%E5%AE%9A#q76-發布刊登的欄位與照片) | 發布刊登的欄位與照片 |
| [Q77](https://github.com/cm4578/SE-2026/wiki/PO-%E6%B1%BA%E5%AE%9A#q77-發布刊登送出後) | 發布刊登送出後 |
| [Q78](https://github.com/cm4578/SE-2026/wiki/PO-%E6%B1%BA%E5%AE%9A#q78-重寄驗證信的頻率) | 重寄驗證信的頻率 |
| [Q79](https://github.com/cm4578/SE-2026/wiki/PO-%E6%B1%BA%E5%AE%9A#q79-註冊的確認密碼密碼規則與暱稱提示) | 註冊的確認密碼、密碼規則與暱稱提示 |
| [Q80](https://github.com/cm4578/SE-2026/wiki/PO-%E6%B1%BA%E5%AE%9A#q80-登入與登出的細節) | 登入與登出的細節 |

以下只列畫面本身的規則：

- 導覽列整條書衣綠，站名前放白底的網站圖示。登入後顯示的暱稱太長時截斷。
- 註冊和登入頁的導覽列只放站名，不放「登入」「註冊」，手機版也不放漢堡選單；頁面下方已經有切換到登入或註冊的連結。
- 做完動作的簡短確認用 toast（Flowbite Toast），例如「已發布刊登」：桌面放左下角，手機貼齊底部，5 秒後消失，也可以手動關閉。需要讀完的訊息（例如重寄驗證信、錯誤）用頁面上的 Alert。
- 登出後直接回首頁，不顯示「已登出」（Q80）。
- 首頁卡片上的書名最多顯示兩行，超過的截斷。
- 版次欄的提示是「例如：初版、第 3 版、修訂版」。
- 刊登詳細頁：桌面版主圖左右有「上一張」「下一張」箭頭，到第一張或最後一張時停用（灰色）。手機版不放箭頭，左右滑動切換。主圖右下角顯示「目前張數 / 總張數」。沒有封面圖時不顯示封面那一列。
- 密碼欄右側用眼睛圖示切換顯示密碼：密碼隱藏時是睜開的眼睛，顯示中換成劃線的眼睛。
- 發布刊登：手機版是單欄表單。桌面版用滿內容區寬度，短欄位兩兩並排：書名和分類、作者和出版社、版次和 ISBN 各一列，封面圖自成一列；書況選項在左，書況補充說明和售價在右；物流方式和付款方式並排；實拍照一列 5 張。
- 註冊、登入和驗證相關頁面：最寬 400 px 的單欄。手機版靠左，桌面版放在畫面中間，文字仍然靠左，不包成卡片。表單下方「已經有帳號？登入」「還沒有帳號？註冊」這一行置中。驗證結果頁的按鈕在手機直向排、撐滿寬，在桌面橫向排。

## 給開發的提醒

- Flowbite 4.0.2 的 carousel 預設會循環，也沒有滑動手勢。頭尾停用箭頭和手機版滑動都要另外寫，例如手機版用 CSS scroll-snap。
- Django 重新顯示表單時不會帶回檔案欄位，要保留照片和封面圖（Q77），得先把上傳的檔案暫存起來。
- 文字、元件和 class 照設計稿做。設計稿和本檔都沒有的欄位、按鈕或連結不要自己加，先列成待確認問題（見 `AGENTS.md` 核心原則 3）。
