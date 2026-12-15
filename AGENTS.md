# AGENTS.md

本檔案給在這個 repo 工作的 AI agent 閱讀。開始任何工作前，先讀完本檔案。

## 專案

- 台科大軟體工程專案（期中與期末），題目是「二手書交易平台」，規格見 `docs/notes/product-spec.md`。
- 期中作業要求用 Waterfall + AI 與 Agile + AI 兩種方法做到需求分析，並畫出系統設計的 UML；期末要走完設計、實作、測試與重構，並繳交程式碼。Agile 的流程見 `docs/agile-ai-workflow.md`。
- 成員兩人：`cm4578` 是 Product Owner（PO），`GaoJie0648` 是 Scrum Master 兼 Developer。
- 看板：[Agile+AI Final](https://github.com/users/cm4578/projects/2)（GitHub Projects）。期中的舊看板已改名為「軟體工程Agile Midterm」並關閉。
- Wiki：[PO 決定](https://github.com/cm4578/SE-2026/wiki/PO-決定)、[AI 使用紀錄](https://github.com/cm4578/SE-2026/wiki/AI-使用紀錄)。這兩份紀錄不在 repo 的檔案裡，直接在網頁上編輯。

## 必讀規範

做下列事情之前，必須先讀完對應的文件並遵守：

| 要做的事 | 先讀 |
|---|---|
| `git commit`、撰寫 PR 標題 | `docs/COMMIT_CONVENTION.md` |
| 建立分支、push、開 PR、合併、打 tag | `docs/GITFLOW.md` |
| 起草或檢查 User Story、Sprint Planning、畫 UML、整理 PO 決定、寫會議紀錄 | `docs/agile-ai-workflow.md` |
| 實作 Story、寫測試、重構、開 agent PR | `docs/agile-ai-workflow.md` 的「單一 Story 流程」第 6、7 步、「測試與重構」與「agent PR」 |
| 實作或修改網站畫面（樣板、樣式） | `docs/design/sprint4/README.md`、`docs/design/sprint5/README.md`（畫面以設計稿為準） |

本檔案只是摘要。細節與本檔案不同時，以上表的文件為準。

## 核心原則

**AI 可以起草，只有人可以接受，每次使用都要記錄。**

1. **人工關卡不能跳過**：Story 由 PO 接受（PO 自己起草的，要先由另一位組員審查並留言）；Sprint 範圍由團隊決定（本組不估 Story Points）；驗收測試由人撰寫或審查後，agent 才開始實作；PR 由作者以外的組員核准並合併；issue 由 PO 驗收後移到 Done，看板會自動關閉 issue。
2. **先問再動作**：commit、push、開 PR、打 tag 之前，必須先取得人的同意。禁止合併或核准 PR，禁止 force push。權限表見 `docs/GITFLOW.md` 8.1 節。
3. **不自行新增需求**：筆記、規格書或 Wiki「PO 決定」沒提到的需求，列成待確認問題，由 PO 決定，禁止直接寫進 Story 或文件。規格書已經排除的功能（例如線上付款、真實物流串接、平台收費）禁止提出。
4. **保留證據**：被拒絕的 Story 與 issue 不要刪除，它們是報告需要的證據。
5. **不放機密**：禁止把機密資料或個資放進 prompt、程式碼或文件。
6. **AI 的範圍依「AI 使用範圍」**：AI 可以起草與檢查，也可以依規格測試實作 Story、補測試與重構，範圍見 `docs/agile-ai-workflow.md` 的「AI 使用範圍」。禁止讓 AI 決定範圍與優先順序、接受 Story 或判定驗收，也禁止無人值守的流程。唯一的例外是不使用 AI 的 Daily 排程，依 [PO 決定 Q81](https://github.com/cm4578/SE-2026/wiki/PO-決定#q81-daily-由排程先貼sm-事後確認) 先貼，由 SM 事後確認。本組不使用 BMAD，原因見同一節。
7. **不改規格測試**：實作 Story 時，禁止修改或刪除規格測試（實作前先 commit 的驗收測試）來讓測試通過。規格測試看起來有錯，就停下來告訴人。禁止建立或修改人寫的測試檔 `test_human_*.py`。補的邊界情況測試放在另一個檔案，見「測試與重構」的「測試檔分類」。
8. **新增套件先問人**：要在 `pyproject.toml` 或 `package.json` 加套件時，先說明用途，由人檢查後才 commit。

## AI 使用紀錄

每次 AI 的產出被採用、修改或拒絕，都在 Wiki 的[「AI 使用紀錄」](https://github.com/cm4578/SE-2026/wiki/AI-使用紀錄)新增一列，欄位依該頁的表格：

- 寫清楚接受、修改或拒絕了什麼，以及原因。AI 出錯的地方也要記錄，報告會用到。
- 時間沒有記錄就寫「未記錄」，禁止事後估算。
- 還沒有人審查時，核准者寫「待 `<帳號>` 審查」，禁止替人填寫核准。
- Wiki 也是 git repo（`SE-2026.wiki.git`）。修改 Wiki 前，先列出要新增或修改的內容，取得人的同意後才存檔或 push。
- agent PR 開 PR 時貼上 `agent-pr`，合併或關閉前在 PR 留言寫出主要的 prompt，並附上移除個資後的對話紀錄，見 `docs/agile-ai-workflow.md` 的「AI 使用紀錄」。

## 語言

- 文件、commit message、PR 與 issue 一律使用繁體中文（台灣用語），對話使用其他語言時也一樣。用語表見 `docs/COMMIT_CONVENTION.md` 3.2 節。
- 分支名稱的描述使用中文，type 維持英文，例如 `docs/12-訂單流程循序圖`。
- UML 用 Mermaid 或 PlantUML 起草，由人修改後才 commit。

## 目錄

| 路徑 | 內容 |
|---|---|
| `AGENTS.md` | 本檔案 |
| `docs/COMMIT_CONVENTION.md` | commit message 規範 |
| `docs/GITFLOW.md` | 分支、PR、發布與 hotfix 流程 |
| `docs/agile-ai-workflow.md` | Agile + AI 工作流程 |
| `docs/notes/` | 需求筆記與題目規格書 |
| `docs/design/sprint4/` | Sprint 4 網頁設計稿：畫面 HTML、截圖、主題變數與網站圖示 |
| `docs/design/sprint5/` | Sprint 5 網頁設計稿：下單、我的訂單、訂單詳情與標記出貨、個人檔案的畫面 HTML 與截圖 |
| [Wiki](https://github.com/cm4578/SE-2026/wiki) | PO 決定、AI 使用紀錄（不在 repo 的檔案裡） |
| [技術棧決策](https://github.com/cm4578/SE-2026/wiki/技術棧決策) | Python Django 全端的選型與原因（Wiki） |
