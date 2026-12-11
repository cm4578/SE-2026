# 更新紀錄

## v0.2.0

### 新功能

- 買家可以從刊登詳細頁下單 [#21](https://github.com/cm4578/SE-2026/issues/21)
- 賣家可以標記訂單出貨 [#23](https://github.com/cm4578/SE-2026/issues/23)
- 使用者可以查看自己的訂單 [#22](https://github.com/cm4578/SE-2026/issues/22)
- 首頁列出最新刊登 [#59](https://github.com/cm4578/SE-2026/issues/59)
- 首頁「看更多刊登」不重新整理頁面 [#59](https://github.com/cm4578/SE-2026/issues/59)
- 首頁「看更多刊登」載入失敗時顯示錯誤提示 [#59](https://github.com/cm4578/SE-2026/issues/59)
- 使用者可以管理個人檔案與收件資訊 [#13](https://github.com/cm4578/SE-2026/issues/13)
- 下單時帶入個人檔案的收件資訊 [#21](https://github.com/cm4578/SE-2026/issues/21)
- 後台只開放給管理員 [#28](https://github.com/cm4578/SE-2026/issues/28)

### 錯誤修正

- 訂單詳情的書名連到刊登，物流加上物流方式 [#21](https://github.com/cm4578/SE-2026/issues/21)
- 標記出貨時記錄物流方式 [#23](https://github.com/cm4578/SE-2026/issues/23)
- 依 PR #74 審查加上錯誤摘要並修正長 Email 換行 [#13](https://github.com/cm4578/SE-2026/issues/13)
- 依 PR #72 審查改用 Flowbite Modal [#23](https://github.com/cm4578/SE-2026/issues/23)
- 打開出貨確認對話框時把焦點移到「返回」 [#23](https://github.com/cm4578/SE-2026/issues/23)
- 依 PR #73 審查修改篩選後沒有訂單的文字 [#22](https://github.com/cm4578/SE-2026/issues/22)
- 依 PR #69 審查修正後台權限判斷與登入表單 [#28](https://github.com/cm4578/SE-2026/issues/28)

### 重構

- 把賣家資格判斷集中到 `User.can_sell()` [#65](https://github.com/cm4578/SE-2026/issues/65)
- 訂單改用共用的提示函式與 toast JS [#23](https://github.com/cm4578/SE-2026/issues/23)

### 文件

- 新增 Sprint 5 網頁設計稿 [#13](https://github.com/cm4578/SE-2026/issues/13) [#21](https://github.com/cm4578/SE-2026/issues/21) [#22](https://github.com/cm4578/SE-2026/issues/22) [#23](https://github.com/cm4578/SE-2026/issues/23)

## v0.1.0

### 新功能

- 建立 Django 專案骨架 [#8](https://github.com/cm4578/SE-2026/issues/8)
- 改為從環境變數讀取 SECRET_KEY [#8](https://github.com/cm4578/SE-2026/issues/8)
- 設定繁體中文語系與台北時區 [#52](https://github.com/cm4578/SE-2026/issues/52)
- 新增上傳檔案的儲存位置與 Pillow [#52](https://github.com/cm4578/SE-2026/issues/52)
- **破壞性變更**　新增用 Email 登入的自訂使用者模型 [#52](https://github.com/cm4578/SE-2026/issues/52)（已經執行過 `migrate` 的本機 `db.sqlite3`
必須先備份並移走，再重新執行 `migrate`。）
- 新增首頁與套用 Tailwind、Flowbite 的共用版型 [#52](https://github.com/cm4578/SE-2026/issues/52)
- 套用設計稿的主題、字型與網站圖示 [#11](https://github.com/cm4578/SE-2026/issues/11)
- Email 比對改成不分大小寫 [#11](https://github.com/cm4578/SE-2026/issues/11)
- 新增註冊與 Email 驗證 [#11](https://github.com/cm4578/SE-2026/issues/11)
- 導覽列依登入狀態顯示並提示 Email 尚未驗證 [#11](https://github.com/cm4578/SE-2026/issues/11)
- 新增登入與登出 [#12](https://github.com/cm4578/SE-2026/issues/12)
- 註冊與驗證頁改用新版設計稿的版面 [#11](https://github.com/cm4578/SE-2026/issues/11)
- 建立書目、刊登與預設書籍分類 [#15](https://github.com/cm4578/SE-2026/issues/15)
- 新增發布刊登頁與伺服器端驗證 [#15](https://github.com/cm4578/SE-2026/issues/15)
- 新增發布刊登頁的照片預覽與不換頁送出 [#15](https://github.com/cm4578/SE-2026/issues/15)
- 改版發布刊登頁並區分送出失敗的原因 [#15](https://github.com/cm4578/SE-2026/issues/15)
- 新增公開的單筆刊登詳細頁 [#18](https://github.com/cm4578/SE-2026/issues/18)

### 錯誤修正

- 讓 Prettier 在 CRLF 換行的檔案上也能通過檢查 [#52](https://github.com/cm4578/SE-2026/issues/52)
- 防止在後台修改已建立帳號的 Email [#11](https://github.com/cm4578/SE-2026/issues/11)
- 防止資料庫存入只差大小寫的重複 Email [#11](https://github.com/cm4578/SE-2026/issues/11)
- 防止 HEAD 請求用掉 Email 驗證連結 [#11](https://github.com/cm4578/SE-2026/issues/11)
- 修正非同步查詢帳號時 Email 會區分大小寫 [#11](https://github.com/cm4578/SE-2026/issues/11)
- 修正登出時帶 next 就不會回首頁 [#12](https://github.com/cm4578/SE-2026/issues/12)
- Daily 排程只認自己貼的留言 [#50](https://github.com/cm4578/SE-2026/issues/50)
- Daily 讀不到分支或 PR 時註明沒有讀到 [#50](https://github.com/cm4578/SE-2026/issues/50)
- 防止 Daily 裡的標題通知帳號或變成連結 [#50](https://github.com/cm4578/SE-2026/issues/50)
- Daily 的 PR 天數改寫成「已開啟 N 天」 [#50](https://github.com/cm4578/SE-2026/issues/50)
- 補列 Daily 讀取失敗時漏掉的開發活動 [#50](https://github.com/cm4578/SE-2026/issues/50)
- 防止 Sprint Goal 裡的 `**` 和 `__` 被刪掉 [#50](https://github.com/cm4578/SE-2026/issues/50)
- 修正 Daily 阻礙段對卡片與 PR 天數的說明 [#50](https://github.com/cm4578/SE-2026/issues/50)
- 移除照片的拍攝位置等資料並限制像素 [#15](https://github.com/cm4578/SE-2026/issues/15)
- 修正書況補充說明的換行被算成兩個字 [#15](https://github.com/cm4578/SE-2026/issues/15)
- 清除發布途中被中止時已寫入的圖片 [#15](https://github.com/cm4578/SE-2026/issues/15)

### 文件

- 新增 commit message 規範
- 禁止用 Closes 自動關閉 issue
- 新增 GitFlow 分支規範
- 新增 AGENTS.md 說明 agent 的工作規則
- 新增工作流程、產品規格與 AI 使用紀錄
- 修正工作流程的分支與 commit 範例
- 記錄制定開發規範的 AI 使用
- 將工作流程的 Repo 連結改為 SE-2026
- 記錄審查開發規範 PR 的 AI 使用
- 移除流程文件中的 BMAD 用法 [#5](https://github.com/cm4578/SE-2026/issues/5)
- 補上需求來源與完成標準 [#5](https://github.com/cm4578/SE-2026/issues/5)
- 修正 README 的專案名稱 [#5](https://github.com/cm4578/SE-2026/issues/5)
- 移除 commit 規範中別的專案的 scope 慣例 [#5](https://github.com/cm4578/SE-2026/issues/5)
- 記錄評估並移除 BMAD 的 AI 使用 [#5](https://github.com/cm4578/SE-2026/issues/5)
- 改為 Agile 組不需要交 SRS [#5](https://github.com/cm4578/SE-2026/issues/5)
- 統一找不到來源的需求的處理方式 [#5](https://github.com/cm4578/SE-2026/issues/5)
- 移除完成標準中合併後會過時的說明 [#5](https://github.com/cm4578/SE-2026/issues/5)
- 在 AI 使用範圍補上拆分與 PR 相關的項目 [#5](https://github.com/cm4578/SE-2026/issues/5)
- 記錄依審查修正流程文件的 AI 使用 [#5](https://github.com/cm4578/SE-2026/issues/5)
- 搬移 PO 決定與 AI 使用紀錄到 Wiki
- 刪除已搬到 Wiki 的 AI 使用紀錄檔
- 新增二手書交易平台 Story 草稿
- 標明 Story 草稿的封存用途
- 加上技術棧決策的 Wiki 連結 [#7](https://github.com/cm4578/SE-2026/issues/7)
- 補上本機啟動步驟 [#8](https://github.com/cm4578/SE-2026/issues/8)
- 新增分類整理的 UML 詳細圖
- 補上 UML 圖的匯出環境與字型說明 [#40](https://github.com/cm4578/SE-2026/issues/40)
- 新增取消訂單循序圖 [#46](https://github.com/cm4578/SE-2026/issues/46)
- 將取消訂單循序圖加入 UML 索引 [#46](https://github.com/cm4578/SE-2026/issues/46)
- 依審查修正取消訂單循序圖 [#46](https://github.com/cm4578/SE-2026/issues/46)
- 流程文件改用新看板 Agile+AI Final
- 補上期末實作階段的工具與完成標準
- 將 Sprint 4 到 6 改為從 11/27 開始
- 期末 Sprint Planning 改用張數，不估點
- 修正規範中過時的關閉 issue 說明與專案範圍
- 修正流程文件中和現行規則不一致的說明
- 補上 Developer 的實作與測試職責
- 補上 PO 起草與技術工作 Issue 的接受規則
- 寫明未完成的卡由 PO 排進下一輪
- 在發布流程加入產生更新紀錄草稿的步驟 [#52](https://github.com/cm4578/SE-2026/issues/52)
- 在 README 補上 git-cliff 的用途 [#52](https://github.com/cm4578/SE-2026/issues/52)
- 將產生更新紀錄改為建議步驟 [#52](https://github.com/cm4578/SE-2026/issues/52)
- 新增 Sprint 4 網頁設計稿
- 設計稿 README 改連到 Wiki 的 PO 決定
- 設計稿的字型改用 fontsource 套件 [#11](https://github.com/cm4578/SE-2026/issues/11) [#12](https://github.com/cm4578/SE-2026/issues/12) [#15](https://github.com/cm4578/SE-2026/issues/15) [#18](https://github.com/cm4578/SE-2026/issues/18)
- 統一設計稿導覽列與內容的斷點 [#11](https://github.com/cm4578/SE-2026/issues/11) [#12](https://github.com/cm4578/SE-2026/issues/12) [#15](https://github.com/cm4578/SE-2026/issues/15) [#18](https://github.com/cm4578/SE-2026/issues/18)
- 設計稿的導覽列圖示改用圖示檔 [#11](https://github.com/cm4578/SE-2026/issues/11) [#12](https://github.com/cm4578/SE-2026/issues/12) [#15](https://github.com/cm4578/SE-2026/issues/15) [#18](https://github.com/cm4578/SE-2026/issues/18)
- 移除設計稿主題沒用到的行高變數 [#11](https://github.com/cm4578/SE-2026/issues/11) [#12](https://github.com/cm4578/SE-2026/issues/12) [#15](https://github.com/cm4578/SE-2026/issues/15) [#18](https://github.com/cm4578/SE-2026/issues/18)
- 依新版畫布重新匯出註冊、登入與風格樣張 [#11](https://github.com/cm4578/SE-2026/issues/11) [#12](https://github.com/cm4578/SE-2026/issues/12)
- 新增 Sprint 4 設計稿的書面風格指導 [#11](https://github.com/cm4578/SE-2026/issues/11) [#12](https://github.com/cm4578/SE-2026/issues/12) [#15](https://github.com/cm4578/SE-2026/issues/15) [#18](https://github.com/cm4578/SE-2026/issues/18)
- 依新版畫布重新匯出 Sprint 4 設計稿 [#11](https://github.com/cm4578/SE-2026/issues/11) [#12](https://github.com/cm4578/SE-2026/issues/12) [#15](https://github.com/cm4578/SE-2026/issues/15)
- 補上登出不顯示提示的 PO 決定出處 [#12](https://github.com/cm4578/SE-2026/issues/12)
- 註明 Daily 讀取筆數的上限 [#50](https://github.com/cm4578/SE-2026/issues/50)
- Daily 改由排程先貼、SM 事後確認 [#50](https://github.com/cm4578/SE-2026/issues/50)
- 註明可以請 AI 起草 Daily 的更正 [#50](https://github.com/cm4578/SE-2026/issues/50)

### 建置

- 建立 uv 專案並固定 Python 與 Django 版本 [#8](https://github.com/cm4578/SE-2026/issues/8)
- 新增同時啟動 Django 與 Tailwind 監看的 npm run dev [#52](https://github.com/cm4578/SE-2026/issues/52)
- 新增 Ruff、djLint 與 Prettier 的檢查與格式化指令 [#52](https://github.com/cm4578/SE-2026/issues/52)
- 新增依 commit 產生更新紀錄與建議版號的指令 [#52](https://github.com/cm4578/SE-2026/issues/52)

### 持續整合

- 新增自動整理看板進度的 Daily 排程 [#50](https://github.com/cm4578/SE-2026/issues/50)
- 改用文字說明 Daily 留言的提醒 [#50](https://github.com/cm4578/SE-2026/issues/50)
- 新增 PR 與推送時執行的檢查流程 [#52](https://github.com/cm4578/SE-2026/issues/52)
- Daily 排程的 checkout 設定對齊 CI [#50](https://github.com/cm4578/SE-2026/issues/50)

### 格式

- 用 Ruff 格式化既有的 Python 檔案
- 用 Prettier 格式化 Daily 排程的檔案 [#50](https://github.com/cm4578/SE-2026/issues/50)

### 測試

- 補上登入轉址與 session 的安全測試 [#12](https://github.com/cm4578/SE-2026/issues/12)
- 修正導覽列測試的名稱並刪除替身路由 [#15](https://github.com/cm4578/SE-2026/issues/15)

### 維護

- 新增 Sprint 紀錄的 Issue 範本 [#50](https://github.com/cm4578/SE-2026/issues/50)
