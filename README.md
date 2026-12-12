# SE-2026

Python Django 全端，選型與原因見 Wiki 的[技術棧決策](https://github.com/cm4578/SE-2026/wiki/技術棧決策)。

## 本機啟動

需要先安裝 [uv](https://docs.astral.sh/uv/getting-started/installation/) 與 [Node.js 24 LTS](https://nodejs.org/zh-tw/download)（內含 npm）。電腦上沒有 Python 3.13 時，uv 會自動下載。

```powershell
uv sync
uv run manage.py migrate
npm ci
npm run dev
```

啟動後打開 http://127.0.0.1:8000/ ，可以看到二手書交易平台首頁。按 `Ctrl+C` 結束開發伺服器與樣式監看。

- `uv sync` 依 `pyproject.toml` 與 `uv.lock` 建立 `.venv/` 並安裝套件。
- `migrate` 會在專案根目錄產生本機資料庫 `db.sqlite3`，這個檔案不進 repo。
- `npm ci` 依 `package-lock.json` 安裝前端套件。`npm run dev` 會先複製 Flowbite 與字型檔，再啟動 Django 開發伺服器與 Tailwind 樣式監看。Tailwind 啟動時會建置 CSS，之後在檔案變更時重新建置。
- `npm run build` 可單獨建置靜態檔案，產生的 CSS、字型檔與 Flowbite JavaScript 由 Django 提供。
- 管理員帳號由團隊在部署時建立：執行 `uv run manage.py createsuperuser`，依提示輸入 Email 與密碼，再到 http://127.0.0.1:8000/admin/ 登入後台。平台只有一種管理員角色，對應 Django 的超級使用者；一般註冊建立的是一般使用者帳號，只勾 `is_staff` 的帳號也不能進後台。
- 註冊後的 Email 驗證信不會真的寄出，會印在執行 `npm run dev` 的終端機。把信裡的連結貼到瀏覽器開啟，就能完成驗證。
- 若曾在這次變更前執行 `migrate`，請先備份並移走既有的 `db.sqlite3`，再執行 `migrate` 建立含自訂使用者模型的本機資料庫。
- `SECRET_KEY` 優先讀取環境變數 `DJANGO_SECRET_KEY`，沒有設定時使用開發用金鑰，只能在本機開發使用。

### 交易期限設定

交易流程的期限可以用環境變數調整，沒有設定時使用下表的預設值。值可以是小數，必須大於 0。

| 環境變數 | 預設值 | 單位 | 用途 |
|---|---|---|---|
| `SHIPPING_DEADLINE_HOURS` | 72 | 小時 | 賣家出貨期限 |
| `SHIPMENT_TRANSIT_HOURS` | 24 | 小時 | 出貨後多久轉為「配送中」 |
| `SHIPMENT_PICKUP_HOURS` | 48 | 小時 | 出貨後多久轉為「已取貨」 |
| `RECEIPT_CONFIRMATION_HOURS` | 72 | 小時 | 取貨後的收貨確認期限 |
| `REVIEW_DEADLINE_DAYS` | 14 | 天 | 評價期限 |

- `SHIPMENT_PICKUP_HOURS` 必須大於 `SHIPMENT_TRANSIT_HOURS`，否則啟動時會報錯。
- 展示時可以縮短期限，例如在 PowerShell 執行 `$env:SHIPMENT_TRANSIT_HOURS = "0.5"`、`$env:SHIPMENT_PICKUP_HOURS = "1"` 後再執行 `npm run dev`，出貨 30 分鐘後轉為「配送中」，1 小時後轉為「已取貨」。

## 開發檢查

- `npm run lint` 檢查 Python、Django 模板與前端原始碼的格式及程式碼規則。
- `npm run format` 套用格式，並自動修正 Ruff 可安全修正的問題。
- 發布時用 git-cliff 依 commit 訊息整理這個版本的變更，產生 `CHANGELOG.md`，不用逐筆翻 commit 就能看出每個版本改了什麼。
- `npm run changelog` 預覽尚未發布的提交，`npm run version:suggest` 顯示參考版號。請依 GitFlow 第 7 節決定實際版號。
- 在 `release/v版本號-描述` 分支手動執行 `npm run changelog:write`，以分支版號寫入 `CHANGELOG.md` 草稿。重跑會更新該版草稿，請在最後一次產生後審閱。

## UML 設計圖

[UML 詳細圖索引](docs/uml/README.md)收錄八張完整版，依結構圖與行為圖分類，提供 SVG、PNG 與 PlantUML 原始檔。
