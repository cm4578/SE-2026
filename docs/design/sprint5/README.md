# Sprint 5 設計稿

本資料夾是 Sprint 5（#13、#21、#22、#23）的網頁設計稿，給開發者和 AI agent 照著實作。主題、字型、網站圖示和共同的版面規則沿用 [Sprint 4 設計稿](../sprint4/README.md)，這裡只放新的畫面和這一輪的規則。

- 來源：Claude 設計畫布「二手書交易平台 Sprint 5 設計稿」（https://claude.ai/artifact/HXE36m6HqJfYNGLyj9buWm，目前只有擁有者能開）
- 匯出時間：2026-12-08，畫布版本 `1796741804-a73c`
- 畫布之後若有修改，要重新匯出本資料夾，否則會照舊版實作。
- 首頁 #59 照 Sprint 4 設計稿的 01 首頁做，後台 #28 用 Django admin，這一輪都沒有另外畫。

## 怎麼用

1. **畫面以 `screens/` 為準。** 每個畫面框有一個 HTML 檔和一張同名截圖。HTML 可以直接搬進 Django 樣板，截圖用來對照外觀。這一輪新增的元件畫在 [`99-style-guide`](screens/99-style-guide.html)；色彩、字體、版面和文字的其他規則見 Sprint 4 的 [`style-guide.md`](../sprint4/style-guide.md)。
2. **Sprint 4 README「怎麼用」的規則照樣適用：** 手機版和桌面版合成一份響應式樣板，桌面版的差異一律加 `lg:`；導覽列的圖示用圖示檔，不照抄 HTML 裡的內嵌 SVG。這一輪沒有新的主題變數，`frontend/input.css` 不用改。
3. **已登入的導覽列以本資料夾的 00 為準**，取代 Sprint 4 的 `00-nav-unverified` 和 `00-nav-verified`。訪客、註冊頁和登入頁的導覽列沿用 Sprint 4。
4. `assets/design-preview.css` 和 `screens/*.html` 開頭的 Google Fonts 連結，只是讓畫面能直接用瀏覽器開啟預覽，不要放進專案。
5. 書名、暱稱、收件資訊、託運單號等範例資料都是虛構的；`href="#"` 是佔位，實作時換成 Django 的 `{% url %}`。

## 畫面清單

共 24 個畫面框。檔名開頭的數字是畫面編號，接在 Sprint 4 後面：00 共用、08 下單 #21、09 我的訂單 #22、10 訂單詳情與標記出貨 #22 #23、11 個人檔案 #13、99 風格樣張。

每頁的主要狀態有桌面版和手機版，其他狀態只畫手機版，桌面版用同一個版面，只換內容。「第一屏」只畫畫面最上面一屏，用來呈現 toast 和對話框。

| 檔名 | 畫面 | 狀態 | 寬度 |
|---|---|---|---|
| [`00-nav-desktop`](screens/00-nav-desktop.html) | 00 導覽列 | 已登入（桌面） | 1280 px |
| [`00-nav-mobile`](screens/00-nav-mobile.html) | 00 導覽列 | 已登入、選單展開（手機） | 375 px |
| [`08-checkout-prefilled-desktop`](screens/08-checkout-prefilled-desktop.html) | 08 下單 #21 | 帶入個人檔案（桌面） | 1280 px |
| [`08-checkout-prefilled-mobile`](screens/08-checkout-prefilled-mobile.html) | 08 下單 #21 | 帶入個人檔案（手機） | 375 px |
| [`08-checkout-blank-mobile`](screens/08-checkout-blank-mobile.html) | 08 下單 #21 | 選宅配、個人檔案沒有收件資訊（手機） | 375 px |
| [`08-checkout-error-mobile`](screens/08-checkout-error-mobile.html) | 08 下單 #21 | 錯誤狀態（手機） | 375 px |
| [`08-checkout-unavailable-mobile`](screens/08-checkout-unavailable-mobile.html) | 08 下單 #21 | 刊登已無法購買（手機） | 375 px |
| [`09-orders-desktop`](screens/09-orders-desktop.html) | 09 我的訂單 #22 | 全部（桌面） | 1280 px |
| [`09-orders-mobile`](screens/09-orders-mobile.html) | 09 我的訂單 #22 | 全部（手機） | 375 px |
| [`09-orders-empty-mobile`](screens/09-orders-empty-mobile.html) | 09 我的訂單 #22 | 沒有訂單（手機） | 375 px |
| [`10-order-seller-desktop`](screens/10-order-seller-desktop.html) | 10 訂單詳情 #22 #23 | 賣家、待出貨（桌面） | 1280 px |
| [`10-order-seller-mobile`](screens/10-order-seller-mobile.html) | 10 訂單詳情 #22 #23 | 賣家、待出貨（手機） | 375 px |
| [`10-order-ship-confirm-mobile`](screens/10-order-ship-confirm-mobile.html) | 10 訂單詳情 #23 | 標記出貨前確認（手機第一屏） | 375 px |
| [`10-order-shipped-mobile`](screens/10-order-shipped-mobile.html) | 10 訂單詳情 #23 | 剛標記出貨（手機第一屏） | 375 px |
| [`10-order-ship-failed-mobile`](screens/10-order-ship-failed-mobile.html) | 10 訂單詳情 #23 | 標記出貨失敗（手機） | 375 px |
| [`10-order-buyer-desktop`](screens/10-order-buyer-desktop.html) | 10 訂單詳情 #21 #22 | 買家剛下單（桌面第一屏） | 1280 px |
| [`10-order-buyer-mobile`](screens/10-order-buyer-mobile.html) | 10 訂單詳情 #21 #22 | 買家剛下單（手機第一屏） | 375 px |
| [`10-order-ended-mobile`](screens/10-order-ended-mobile.html) | 10 訂單詳情 #22 | 賣家、訂單完成（手機） | 375 px |
| [`11-profile-desktop`](screens/11-profile-desktop.html) | 11 個人檔案 #13 | 已填寫（桌面） | 1280 px |
| [`11-profile-mobile`](screens/11-profile-mobile.html) | 11 個人檔案 #13 | 已填寫（手機） | 375 px |
| [`11-profile-saved-mobile`](screens/11-profile-saved-mobile.html) | 11 個人檔案 #13 | 儲存後（手機第一屏） | 375 px |
| [`11-profile-error-mobile`](screens/11-profile-error-mobile.html) | 11 個人檔案 #13 | 錯誤狀態（手機） | 375 px |
| [`11-profile-unverified-mobile`](screens/11-profile-unverified-mobile.html) | 11 個人檔案 #13 | Email 未驗證（手機） | 375 px |
| [`99-style-guide`](screens/99-style-guide.html) | 99 風格樣張 | Sprint 5 新增元件 | 1280 px |

## 已定案的規則

需求面的決定記在 Wiki「PO 決定」，以 Wiki 為準：

| 題目 | 內容 |
|---|---|
| [Q92](https://github.com/cm4578/SE-2026/wiki/PO-%E6%B1%BA%E5%AE%9A#q92-我的訂單與個人檔案的入口) | 我的訂單與個人檔案的入口 |
| [Q93](https://github.com/cm4578/SE-2026/wiki/PO-%E6%B1%BA%E5%AE%9A#q93-下單頁與下單成功後) | 下單頁與下單成功後 |
| [Q94](https://github.com/cm4578/SE-2026/wiki/PO-%E6%B1%BA%E5%AE%9A#q94-手機號碼與取貨門市的格式) | 手機號碼與取貨門市的格式 |
| [Q95](https://github.com/cm4578/SE-2026/wiki/PO-%E6%B1%BA%E5%AE%9A#q95-我的訂單的分頁) | 我的訂單的分頁 |
| [Q96](https://github.com/cm4578/SE-2026/wiki/PO-%E6%B1%BA%E5%AE%9A#q96-訂單詳情的收件資訊物流與標記出貨) | 訂單詳情的收件資訊、物流與標記出貨 |
| [Q97](https://github.com/cm4578/SE-2026/wiki/PO-%E6%B1%BA%E5%AE%9A#q97-個人檔案的-email-未驗證畫面) | 個人檔案的 Email 未驗證畫面 |

收件資訊的欄位與驗證見 [F1](https://github.com/cm4578/SE-2026/wiki/PO-%E6%B1%BA%E5%AE%9A#f1-收件資訊欄位) 和 [Q55](https://github.com/cm4578/SE-2026/wiki/PO-%E6%B1%BA%E5%AE%9A#q55-暱稱與收件資料驗證)，我的訂單的篩選與排序見 [Q60](https://github.com/cm4578/SE-2026/wiki/PO-%E6%B1%BA%E5%AE%9A#q60-我的訂單清單篩選與排序)。

以下只列畫面本身的規則。

### 導覽列（00）

- 登入後依序是「發布刊登」「我的訂單」和暱稱選單。暱稱選單用 Flowbite Dropdown，按暱稱展開「個人檔案」「登出」。
- 在我的訂單和訂單詳情時，「我的訂單」加底線，並標上 `aria-current="page"`。
- 手機版的選單依序是「已登入：暱稱」「發布刊登」「我的訂單」「個人檔案」「登出」。

### 下單（08）

- 從刊登詳細頁的「下單」進入。桌面版左邊是表單，右邊是「訂單內容」（書、書況、賣家、售價）；手機版的訂單內容放在表單上面。
- 物流方式和付款方式用 Sprint 4 的選項卡，改成單選，只列賣家為這筆刊登設定的方式。只有一種時預先選好。
- 收件資訊依物流方式顯示：超商取貨填「取貨門市」，宅配填「收件地址」。個人檔案有存時帶入，提示「已帶入個人檔案的收件資訊。這裡的修改只用在這筆訂單，不會改到個人檔案。」；沒有存時提示「在個人檔案存好收件資訊，下次下單會自動帶入。」
- 送出後有錯：頁面上方的錯誤摘要列出要修正的欄位並連到欄位，欄位下方顯示錯誤，做法同 Sprint 4 的發布刊登。
- 送出時刊登已經無法購買（例如別人先下單）：顯示「這筆刊登目前無法購買，訂單沒有成立。」和「回首頁」。
- 欄位用 `maxlength` 限制長度：收件人姓名 50、取貨門市 50、收件地址 200。手機號碼設 12，輸入連字號時才看得到錯誤訊息，不會被默默截斷。

### 我的訂單（09）

- 依狀態篩選用 Flowbite Tabs 的底線樣式，以連結切換。選中的加 2 px 書衣綠底線，並標上 `aria-current="page"`。手機版放不下時左右滑動。
- 桌面版是表格：書籍、你的身分、成交價、下單時間、狀態，最後一欄是「查看訂單」。手機版是清單，整列都能點，書名右邊是狀態標籤，下一行是「你是賣家・下單時間」。
- 一次列 10 筆，下面是「看更多訂單」（Q95）。
- 沒有任何訂單時，顯示「目前還沒有訂單」和「看最新刊登」。

### 訂單詳情與標記出貨（10）

- 從「查看訂單」進入，上方有「回我的訂單」。桌面版左邊依序是書籍、物流（出貨後才有）、訂單資料、收件資訊，右邊是訂單狀態卡；手機版的訂單狀態卡在最上面。
- 訂單狀態卡：狀態標籤加一句說明。賣家在「待出貨」時多一個「標記出貨」按鈕，下面提示「標記後訂單變成「運送中」，系統會自動產生託運單號。」
- 按「標記出貨」先開確認對話框（Flowbite Modal），寫出書名並說明不能復原。按對話框裡的「標記出貨」才送出，「返回」關閉對話框。成功後留在詳情頁，顯示 toast「已標記出貨」。
- 標記失敗（訂單已經不是「待出貨」）：頁面上方顯示「這筆訂單已經不是「待出貨」，無法標記出貨。」
- 物流區塊列出物流狀態、託運單號和出貨時間（Q96）。
- 賣家在「訂單完成」「已取消」時，收件資訊區塊改成「訂單已結束，收件資訊不再顯示。」（Q96）

### 個人檔案（11）

- 從暱稱選單的「個人檔案」進入，分「帳號」和「收件資訊」兩區。桌面版的區塊標題和說明在左、欄位在右；手機版單欄。
- Email 用唯讀輸入框，提示「Email 目前不能修改」。暱稱的提示是「1–20 個字」。
- 收件資訊四欄都選填，區塊說明是「選填。下單時會帶入所選物流方式需要的欄位，也可以在下單時改。」
- 儲存成功後留在本頁，顯示 toast「已儲存個人檔案」。錯誤的呈現同下單。
- Email 未驗證時不顯示表單，改成「驗證 Email 後才能編輯個人檔案。」和「重寄驗證信」，下面列出 Email 和暱稱（Q97）。

### 共用

- 訂單狀態標籤用 Flowbite Badge，文字就是狀態名稱：待出貨、運送中、待確認收貨用書衣綠淺底配書衣綠字；爭議處理中用錯誤淺底配深紅字；訂單完成用淺灰面配鉛筆黑字；已取消用淺灰面配次要灰字。
- 日期時間寫成 `2026/12/08 14:30`（24 小時制，月和日補零）。售價同 Sprint 4，不加千分位。手機號碼照使用者填的顯示，不另外加連字號。

## 給開發的提醒

- 訂單狀態卡的說明只寫了賣家的「待出貨」「運送中」「訂單完成」，以及買家的「待出貨」「運送中」。其他狀態在 Sprint 5 還不會出現，說明文字還沒定，要用到時先問 PO。
- 篩選某個狀態卻沒有訂單時要顯示什麼，設計稿沒有畫，實作前先問 PO。
- 對話框裡的「標記出貨」在設計稿是一般按鈕，實作時改成送出 POST 表單的按鈕。
- 文字、元件和 class 照設計稿做。設計稿和本檔都沒有的欄位、按鈕或連結不要自己加，先列成待確認問題（見 `AGENTS.md` 核心原則 3）。
