# Sprint 4 設計稿

本資料夾是 Sprint 4（#11、#12、#15、#18）的網頁設計稿，給開發者和 AI agent 照著實作。

- 來源：Claude 設計畫布「二手書交易平台 Sprint 4 設計稿」（https://claude.ai/artifact/Fr5Nyxmkhxwx6HVkehZSFV，目前只有擁有者能開）
- 匯出時間：2026-12-01，畫布版本 `1796123741-2620`
- 畫布之後若有修改，要重新匯出本資料夾，否則會照舊版實作。

## 怎麼用

1. **畫面以 `screens/` 為準。** 每個畫面框有一個 HTML 檔和一張同名截圖。HTML 用的是 Flowbite 4 的元件結構和 Tailwind CSS 4 的 class，可以直接搬進 Django 樣板；截圖用來對照外觀。
2. **手機版和桌面版要合成一份響應式樣板。** 設計稿每個寬度各畫一份（手機 375 px、桌面 1280 px），所以 HTML 裡沒有 `md:`、`lg:` 前綴。實作時以手機版為基礎，桌面版的差異加上 `lg:` 前綴；導覽列在 `md:` 以上就不收成漢堡選單。內容區最寬 1024 px（`max-w-5xl`），手機版左右留 16 px（`px-4`）。
3. **主題只改 `frontend/input.css`。** 用 `assets/frontend-input.css` 整個取代它：第一行載入思源黑體和思源宋體，後面是依風格指導覆寫的 Flowbite 主題變數。樣板裡不要另外寫色碼。
4. **`templates/base.html` 要調整結構。** 目前整頁包在 `<main class="mx-auto max-w-5xl px-6 py-12">` 裡；設計稿是整條的導覽列在最上面，下面是 Email 未驗證提示列（需要時才出現），再下面才是內容區。
5. **網站圖示：** 把 `assets/favicon.svg` 和 `assets/apple-touch-icon.png` 放進 `static/`，並在 `base.html` 加上 `<link rel="icon">` 和 `<link rel="apple-touch-icon">`。
6. `assets/design-preview.css` 只是讓 `screens/*.html` 能直接用瀏覽器開啟預覽，不要放進專案。
7. 書名、賣家暱稱、價格、Email 等範例資料都是虛構的；`href="#"` 是佔位，實作時換成 Django 的 `{% url %}`。

## 畫面清單

共 43 個畫面框。檔名開頭的數字是畫面編號：00 共用、01 首頁、02 發布刊登 #15、03 刊登詳細頁 #18、04 註冊 #11、05 驗證信已寄出 #11、06 驗證結果 #11、07 登入 #12、99 風格樣張。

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
| [`04-register-blank-mobile`](screens/04-register-blank-mobile.html) | 04 註冊 #11 | 空白表單 | 375 px |
| [`04-register-error-mobile`](screens/04-register-error-mobile.html) | 04 註冊 #11 | 錯誤狀態 | 375 px |
| [`05-verify-sent-mobile`](screens/05-verify-sent-mobile.html) | 05 驗證信已寄出 #11 | 已寄出 | 375 px |
| [`05-verify-resent-mobile`](screens/05-verify-resent-mobile.html) | 05 驗證信已寄出 #11 | 重寄後 | 375 px |
| [`06-verify-result-success-mobile`](screens/06-verify-result-success-mobile.html) | 06 驗證結果 #11 | 成功 | 375 px |
| [`06-verify-result-used-mobile`](screens/06-verify-result-used-mobile.html) | 06 驗證結果 #11 | 連結已使用過 | 375 px |
| [`06-verify-result-expired-in-mobile`](screens/06-verify-result-expired-in-mobile.html) | 06 驗證結果 #11 | 連結已逾期（已登入） | 375 px |
| [`06-verify-result-expired-out-mobile`](screens/06-verify-result-expired-out-mobile.html) | 06 驗證結果 #11 | 連結已逾期（未登入） | 375 px |
| [`06-verify-result-replaced-in-mobile`](screens/06-verify-result-replaced-in-mobile.html) | 06 驗證結果 #11 | 連結已被新連結取代（已登入） | 375 px |
| [`06-verify-result-replaced-out-mobile`](screens/06-verify-result-replaced-out-mobile.html) | 06 驗證結果 #11 | 連結已被新連結取代（未登入） | 375 px |
| [`06-verify-result-invalid-in-mobile`](screens/06-verify-result-invalid-in-mobile.html) | 06 驗證結果 #11 | 連結無效（已登入） | 375 px |
| [`06-verify-result-invalid-out-mobile`](screens/06-verify-result-invalid-out-mobile.html) | 06 驗證結果 #11 | 連結無效（未登入） | 375 px |
| [`06-verify-result-verified-link-mobile`](screens/06-verify-result-verified-link-mobile.html) | 06 驗證結果 #11 | 已驗證的人打開失效連結 | 375 px |
| [`07-login-blank-mobile`](screens/07-login-blank-mobile.html) | 07 登入 #12 | 空白表單 | 375 px |
| [`07-login-error-mobile`](screens/07-login-error-mobile.html) | 07 登入 #12 | 錯誤狀態 | 375 px |
| [`99-style-guide`](screens/99-style-guide.html) | 99 風格樣張 | — | 1280 px |

## 已定案的規則

以下是 2026-12-01 設計討論時定案的內容，**還沒有同步到 Wiki「PO 決定」**；和 Issue 或 Wiki 有出入時，請先找 PO 確認。

### 導覽列與訊息

- 導覽列整條書衣綠，站名前放白底的網站圖示。登入後在「登出」前顯示暱稱，太長時截斷。
- Email 尚未驗證時，導覽列下方顯示黃色提示列。頁面本身在處理驗證時不顯示：發布刊登的未驗證狀態、05、06。
- 做完動作的簡短確認用 toast（Flowbite Toast），例如「已發布刊登」「已登出」：桌面放左下角，手機貼齊底部，5 秒後消失，也可以手動關閉。需要讀完的訊息（例如重寄驗證信、錯誤）用頁面上的 Alert。

### 頁面之間的導向

- 註冊後自動登入，進到「請到信箱完成驗證」（05）。
- 登入後回到登入前的頁面，沒有的話回首頁。登出後回首頁，顯示「已登出」toast。
- 06 的「登入後重寄」：登入後直接重寄，進到 05 的「重寄後」畫面。
- 訪客在詳細頁按「下單」要先登入，登入後回到這筆刊登（下單流程屬於 #21）。
- 發布成功後導向這筆刊登的詳細頁，顯示「已發布刊登」toast。

### 首頁

- 列出最新 12 筆「上架中」的刊登，依首次發布時間由新到舊。下方的「看更多刊登」載入下 12 筆。
- 卡片上的書名最多顯示兩行，超過的截斷。
- 售價不加千分位。

### 發布刊登

- 字數上限：書名 100、作者 100、出版社 50、版次 20、書況補充說明 200。版次是自由填寫的文字，提示「例如：初版、第 3 版、修訂版」。
- 書況補充說明選填，會顯示在詳細頁的書況說明下方。
- 封面圖選填一張：JPEG、PNG 或 WebP，5 MB 以內；選了以後可以預覽、更換、移除。
- 實拍照 1–5 張，第 1 張會顯示在首頁的刊登卡片上。不提供調整順序。選滿 5 張時上傳區停用。
- 驗證失敗重新顯示表單時，已選的實拍照和封面圖要保留。
- 填的 ISBN 和平台上既有的書目相同時，在 ISBN 欄下方提示：發布後會沿用已存的書名、作者、出版社、版次、分類和封面。

### 刊登詳細頁

- 桌面版主圖左右有「上一張」「下一張」箭頭，到第一張或最後一張時停用（灰色）。手機版不放箭頭，左右滑動切換。主圖右下角顯示「目前張數 / 總張數」。
- 選填的書籍資料（作者、出版社、版次、ISBN）沒填時顯示「未提供」；沒有封面圖時不顯示封面那一列。
- 賣家本人：「下單」停用，旁邊寫「這是你的刊登」。Email 未驗證的使用者：「下單」停用，旁邊寫「驗證 Email 後才能下單」（依據 Wiki Q1、Q45、Q54）。

### Email 驗證與帳號

- 已完成驗證的人打開逾期、被取代或無效的連結時，不提供重寄，只顯示「你的 Email 已經完成驗證，不需要再使用這個連結。」
- 註冊和登入的密碼欄右側有「顯示」按鈕，可以切換成明碼。密碼規則依 Django 內建。

## 給開發的提醒

- Flowbite 4.0.2 的 carousel 預設會循環，也沒有滑動手勢。頭尾停用箭頭和手機版滑動都要另外寫，例如手機版用 CSS scroll-snap。
- Django 重新顯示表單時不會帶回檔案欄位，要保留照片和封面圖，得先把上傳的檔案暫存起來。
- 文字、元件和 class 照設計稿做。設計稿和本檔都沒有的欄位、按鈕或連結不要自己加，先列成待確認問題（見 `AGENTS.md` 核心原則 3）。
