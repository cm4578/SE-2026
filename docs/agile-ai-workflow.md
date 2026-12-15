# Agile + AI 工作流程

本文件說明本組如何結合 Agile 與 AI 完成軟體工程專案，期中與期末都適用。期末要走完設計、實作、測試與重構，所以另外規定先寫測試、測試檔分類與重構的做法，見「單一 Story 流程」第 6 步與「測試與重構」。

核心原則：**AI 可以起草，只有人可以接受，每次使用都要記錄。** 期末起，agent 可以寫程式與測試，但只有人可以合併。

## 專案資訊

| 項目 | 內容 |
|---|---|
| 題目 | [二手書交易平台](https://claude.ai/artifact/45bP7bdGCfo4SwNeKEkFFC) |
| Repo | [cm4578/SE-2026](https://github.com/cm4578/SE-2026) |
| 看板 | [Agile+AI Final](https://github.com/users/cm4578/projects/2)，設定見「看板設定」。期中的舊看板已改名為「軟體工程Agile Midterm」並關閉，保留為期中證據 |
| Wiki | [PO 決定](https://github.com/cm4578/SE-2026/wiki/PO-決定)、[AI 使用紀錄](https://github.com/cm4578/SE-2026/wiki/AI-使用紀錄) |
| 成員 | `cm4578`、`GaoJie0648`，共兩人 |
| 架構制定完成 | 2026-11-08 |
| 期末繳交截止日 | 待確認 |
| 繳交程式碼 | 需要 |
| 本文件範圍 | 只涵蓋 Agile + AI，不含 Waterfall |
| BMAD | 不採用，原因見「AI 使用範圍」 |
| Story 起草與檢查工具 | Claude Opus 5.5、GPT Astra 6.2／Sol 6.2 |
| Agile 組是否需交 SRS | 不需要 |
| 技術棧 | Python Django 全端，見 Wiki 的[技術棧決策](https://github.com/cm4578/SE-2026/wiki/技術棧決策) |
| 核心模組 | `orders`，量測覆蓋率與變異分數時使用，見「測試與重構」 |

## 工作流總覽

```mermaid
flowchart TD
    A[全組：蒐集需求，寫筆記] --> B[Dev + AI：起草 Story，自動進 AI Draft]
    B --> C[Dev + AI：用 INVEST 檢查]
    C --> D{PO 審查}
    D -- 需求不清 --> B
    D -- AI 自行新增 --> X[關閉並記錄原因]
    D -- 接受 --> E[Backlog：PO 排優先順序]
    E --> F[全組 Sprint Planning：挑 Story 並承諾，移到 Ready]
    F --> T[In progress：開分支，先 commit 會失敗的驗收測試]
    T --> G[agent 實作到測試通過，不能改驗收測試]
    G --> H[In review：PR 連結 Issue，組員審查 diff 後合併]
    H --> I{PO 確認驗收測試通過，對照驗收條件}
    I -- 不符合 --> G
    I -- 符合 --> J[Done]
    J --> K[全組：Sprint Review 與 Retrospective]
    K --> E
```

### 四個不能省略的人工關卡

1. PO 接受 Story，才能進入 Backlog。
2. 團隊決定這一輪做哪些 Story 並承諾 Sprint，才能進入 Ready。
3. 驗收測試由人撰寫，或由 agent 起草、人逐條審查，agent 才能開始實作。
4. 組員審查 PR 的 diff、驗收測試全部通過、PO 驗收後，才能進入 Done。

## 角色

本組只有兩人，因此一人擔任 PO，另一人兼任 SM 與主要 Developer。

| 成員 | 角色 | 職責 |
|---|---|---|
| `cm4578` | Product Owner（PO） | 決定優先順序，接受或拒絕 Story，驗收成果，審查對方的 PR |
| `GaoJie0648` | Scrum Master（SM）＋ Developer | 維護看板、會議紀錄與 Wiki 的「AI 使用紀錄」，操作 AI 起草與檢查 Story、拆 Task、畫 UML、實作與測試 |

兩人協作時要遵守：

- 操作 AI 起草的人，不能接受同一份內容。例外是 PO 自己起草的 Story 或 Issue：依作業要求仍由 PO 接受，但要先由另一位組員審查並留言。
- PR 作者不能審查自己的 PR。
- 兩人都要了解全部內容，因為任何成員都可能被要求解釋報告或程式碼。agent 寫的程式也一樣，合併前要有人能解釋每一行。

報告要寫清楚 AI 只負責提案，由真人 PO 接受。

## 紀錄放在哪裡

依內容的性質分成五個地方。同一件事只寫在一個地方，其他地方只放連結。

| 放在哪裡 | 放什麼 | 怎麼更新 |
|---|---|---|
| repo 的 `docs/` | 流程與規範、題目規格書、UML | 開 PR，由另一人審查 |
| [Wiki](https://github.com/cm4578/SE-2026/wiki) | 「PO 決定」、「AI 使用紀錄」與「技術棧決策」 | 直接在網頁上編輯，不用開 PR |
| Sprint 紀錄 Issue | 所有會議紀錄 | 留言。建立時貼 `sprint-record`，不放進看板 |
| 看板 | Story 的進度 | 移動卡片 |
| PR 的留言 | agent PR 的 prompt 與對話紀錄，見「AI 使用紀錄」 | PR 合併或關閉前留言，對話紀錄用附件 |

PO 決定與 AI 使用紀錄每天都會增加。放在 repo 要開 PR 才看得到，兩人在不同分支各加一列也會衝突，所以放在 Wiki。Wiki 的每次修改都會留下紀錄，可以在頁面的 History 查到誰在什麼時候改了什麼。

### PO 決定

1. 待確認問題由 PO 決定。AI 可以說明問題、提出選項，或依 PO 的回答整理文字，PO 確認後才存到 Wiki 的「PO 決定」。
2. 依日期加一個段落，每題用「Q<編號> <標題>」當小標題，例如 `### Q15 買家收件資訊`，Story 才能連到那一題。
3. 標明決定的來源：PO 自己回答，或是「AI 提議」「AI 解讀」「AI 推薦」後經 PO 採用。
4. 存檔後，在當期的 Sprint 紀錄 Issue 留言寫題號與 Wiki 連結。Wiki 改了不會通知組員，要靠這則留言通知。
5. 決定的內容只寫在 Wiki。Story、會議紀錄與其他文件只寫題號與連結。

## 準備工作（Sprint 0）

1. 把題目規格書匯出到 `docs/notes/product-spec.md`，並在 Wiki 建立「PO 決定」與「AI 使用紀錄」兩頁。
2. 確認兩人都有 Project 的寫入權限。
3. 設定 Project：
   - **Status**：AI Draft → Backlog → Ready → In progress → In review → Done
   - **Priority**：P0、P1、P2
   - **Story Points**：Number 欄位。期末不估點，欄位保留但不填，見「單一 Story 流程」第 5 步
   - **Sprint**：Iteration 欄位，在網頁上建立
   - **標籤**：`ai-drafted`、`ambiguous`、`missing`、`ai-invented`、`sprint-record`、`agent-pr`

   以上是期末看板 Agile+AI Final 的設定，視圖與自動化見下一節「看板設定」。期中看板的 Status 是 Backlog → AI Draft → Ready → In Progress → In Review → Done，沒有 Priority 欄位與 `sprint-record` 標籤。`agent-pr` 是期末為了統計 agent PR 新增的標籤。
4. 依 [`GITFLOW.md`](GITFLOW.md) 建立 `develop`，並設定 `main` 與 `develop` 的分支保護，合併 PR 至少要另一人核准。
5. 確認 Project 與 Repo 助教都能開啟，並定期截圖保留。

## 看板設定

期末使用 [Agile+AI Final](https://github.com/users/cm4578/projects/2)，11/19 設定完成。

### 狀態

| 狀態 | 意思 | 怎麼移進來 |
|---|---|---|
| AI Draft | 草稿，等 PO 審查 | 新 Issue 自動加入 |
| Backlog | PO 已接受，還沒排進 Sprint | PO 接受後手動移 |
| Ready | 本輪已承諾，還沒開工 | Sprint Planning 填好欄位後手動移 |
| In progress | 開發中 | 負責人開工時手動移 |
| In review | PR 審查中 | PR 連結 Issue 時自動移 |
| Done | PO 驗收完成 | PO 留言接受後手動移，Issue 會自動關閉 |

### 欄位

| 欄位 | 內容 | 誰填、何時填 |
|---|---|---|
| Priority | P0、P1、P2 | PO，接受 Story 時 |
| Story Points | 期末不使用，欄位保留但不填 | 不估點，改用張數，見「單一 Story 流程」第 5 步 |
| Sprint | Iteration，每輪 1 週，日期見「Sprint 固定節奏」 | 全組，Sprint Planning 時 |

### 視圖

| 視圖 | 用途 |
|---|---|
| 本期 Sprint | 第一個分頁，平常看這個。篩選 `sprint:@current`，只顯示本期的卡，欄位頂端顯示卡片張數 |
| Backlog | 全部卡片 |
| Priority board | 依 Priority 分組 |
| Team items | 表格，可以直接改 Priority |
| Roadmap | 時間軸 |
| My items | 指派給自己的卡 |

### 自動化

- 新開的 Issue 自動加入看板，狀態設為 AI Draft。條件是 `is:issue is:open -label:sprint-record`，所以貼了 `sprint-record` 的 Issue 不會加入。
- 看板上的 Issue 新增子 Issue 時，子 Issue 也會自動加入。
- PR 連結 Issue 時，卡片自動移到 In review。PR 開到 `develop`，GitHub 不會依 PR 內文的 `Refs` 或 `Closes` 建立連結，要在 PR 右側的 Development 手動連結。
- 「Pull request merged」維持預設開啟，只作用在 PR 卡片：PR 合併後設為 Done。看板只自動加入 Issue，平常沒有 PR 卡片，所以不會移動 Issue 的卡片。
- 卡片移到 Done 時，Issue 自動關閉。
- 「Item closed」自動化已關閉，所以直接關閉 Issue 不會把卡片移到 Done。PO 驗收通過的卡移到 Done 結案，不要直接關閉 Issue。被拒絕的草稿以 "Close as not planned" 關閉，不移到 Done（見「PO 審查」）；Sprint 紀錄 Issue 不在看板上，Sprint 結束時直接關閉。

### 標籤

`sprint-record` 只貼在 Sprint 紀錄 Issue，讓它不加入看板。不小心加進看板時，補貼標籤，再把卡片從看板移除，Issue 本身不受影響。

`agent-pr` 只貼在 PR，標出 agent PR，定義見「agent PR」。

## 單一 Story 流程

以下用「二手書交易平台」當例子。

### 1. 蒐集需求（全組）

以題目規格書為起點，討論後把補充筆記寫進 `docs/notes/`。PO 對待確認問題的決定寫進 Wiki 的「PO 決定」，見「紀錄放在哪裡」。不要放機密資料或個資。

### 2. AI 起草（Developer）

起草工具是 Claude Opus 5.5、GPT Astra 6.2／Sol 6.2。不論使用哪個工具，prompt 都要包含下列要求：

```text
根據 docs/notes/product-spec.md 與 Wiki「PO 決定」起草 User Story，
每條附 Given/When/Then 驗收條件。兩者都沒提到的需求，
不要自行補上，改列成待確認問題。
```

把輸出建成 Issue 並加上 `ai-drafted`（Issue 會自動加入看板的 AI Draft 欄），再記錄到 Wiki 的「AI 使用紀錄」。

Story 格式：

```markdown
身為 <使用者>，我想要 <功能>，以便 <價值>。

## 驗收條件
- [ ] Given ... When ... Then ...

## 需求來源
- 驗收條件 1：`docs/notes/<檔案>` 的「<段落>」
- 驗收條件 2：Wiki「PO 決定」的 [Q<編號>](<該題的連結>)

## AI 紀錄
- 工具／模型：
- 起草者：
- 待確認問題：
```

### 3. 檢查 Story（Developer）

檢查工具是 Claude Opus 5.5、GPT Astra 6.2／Sol 6.2。不論使用哪個工具，prompt 都要包含下列要求：

```text
用挑錯的角度檢查 Issue #12，逐項對照 INVEST，
找出模糊、遺漏或筆記沒提到的內容。
```

把結果貼到 Issue 留言。

接著由人逐條核對「需求來源」。在 `docs/notes/` 與 Wiki「PO 決定」都找不到來源的驗收條件，在 Issue 留言列出並加上 `ai-invented`，由 PO 決定向利害關係人確認後補上來源，或從 Story 移除該條（原文保留在留言）；整條 Story 都沒有來源時，才依第 4 步關閉。

### 4. PO 審查（PO）

| 結果 | 動作 |
|---|---|
| 接受 | 留言記錄接受內容與修改，移到 Backlog，並填 Priority |
| 需求不清 | 加上 `ambiguous` 或 `missing`，PO 的決定寫進 Wiki「PO 決定」，修改後再審 |
| AI 自行新增 | 加上 `ai-invented`，以 "Close as not planned" 關閉並寫明原因 |

例如規格書已排除線上付款，AI 若提出金流功能，就屬於 `ai-invented`。

被拒絕的 Story 不要刪除，它們是報告需要的證據。

技術工作 Issue（例如 #52）用「範圍」「不在範圍內」「完成條件」取代驗收條件，並附來源，不另做 INVEST 檢查。接受方式同上表，驗收時對照完成條件。

### 5. Sprint Planning（全組）

本組不估 Story Points，改用張數決定這一輪做多少。課程講義 Chapter 2 Processes 第 115 張投影片指出，Scrum 不強制使用 Story Points。

1. 依 Priority 從 Backlog 挑 Story。
2. 挑之前確認每張大小差不多。太大的先拆，AI 可以建議拆法，拆出來的 Story 依第 4 步由 PO 接受。
3. 依上一輪移到 Done 的張數，決定這一輪挑幾張。沒有上一輪資料時，由負責開發的人判斷一週做得完的量，寧可少挑。
4. 填寫 `Sprint` 與負責人，移到 Ready。
5. 用「Sprint 紀錄」範本開一張 Sprint 紀錄 Issue，寫下目標與承諾的 Story。範本會自動貼上 `sprint-record`；不用範本時，建立時就要貼，否則會被自動加進看板。

### 6. 執行（Developer）

1. 負責人把 Story 移到 In progress。
2. 依 [`GITFLOW.md`](GITFLOW.md) 從 `develop` 開分支，例如 `feature/37-互相評價`、`docs/12-訂單流程循序圖`。
3. 文件類 Story：請 AI 起草 UML 或文件，由人修改。UML 用 Mermaid 或 PlantUML。接著跳到第 8 點。
4. 實作類 Story **先寫驗收測試**：依驗收條件寫測試，每條驗收條件至少一個測試，測試的 docstring 寫出對應第幾條。測試由人撰寫，或由 agent 起草、人逐條審查，檔名依「測試與重構」的「測試檔分類」。這些測試就是規格，以下稱為「規格測試」。
5. **確認規格測試會失敗**：功能還沒做，規格測試應該失敗（failures 或 errors）。記下失敗的摘要，例如 `FAILED (errors=3)`，之後貼到 PR。接著單獨 commit 規格測試：

   ```text
   test: 新增互相評價的驗收測試

   Refs #37
   ```

   這個 commit 的測試本來就會失敗，是 `COMMIT_CONVENTION.md` 第 8 節「每個 commit 都能通過測試」的例外。
6. **agent 實作到測試通過**：agent 依規格測試實作，禁止修改或刪除規格測試。agent 可以補邊界情況的測試，但要放在另一個測試檔，另開 `test:` commit。agent 新增套件時，由人檢查後才能 commit。
7. **規格測試有錯時**：agent 停下來告訴人，由人修改測試，單獨 commit，並在 PR 說明原因。agent 改了或刪了規格測試來讓測試通過，這一步就算失敗：由人捨棄或 revert agent 這次的 commit，從規格測試的 commit 重新實作。
8. commit 前由人確認，message 遵守 [`COMMIT_CONVENTION.md`](COMMIT_CONVENTION.md)，issue 編號放在 footer：

   ```text
   docs: 新增訂單流程循序圖

   Refs #12
   ```

### 7. 審查 PR（另一人）

開 PR 到 `develop`，內文寫 `Refs #12`，另外在 PR 右側的 Development 手動連結 Issue，看板會自動把 Story 移到 In review。`develop` 不是預設分支，GitHub 不會依 PR 內文建立連結，所以一定要手動連結。PR 內文依 [`GITFLOW.md`](GITFLOW.md) 4.4 節的範本，寫出規格測試的 commit 與實作前失敗的摘要。agent PR 另外貼上 `agent-pr` 標籤，見「agent PR」。

一個 PR 只做一張 Story。diff 大到審不完時，請作者拆成幾個 PR。審查者要做到下列幾點：

- 看 diff 本身，不是看 agent 在 PR 或對話裡的說明。
- 確認規格測試的 commit 在實作之前，而且之後沒有被 agent 修改或刪除。切到 PR 的分支後執行下列指令，沒有輸出就代表沒被改過；有輸出時，確認每一處都是人改的，而且 PR 有寫原因：

  ```bash
  git diff <規格測試的 commit> HEAD -- <規格測試檔>
  ```

- 確認 CI 通過。
- agent 新增套件時（`pyproject.toml`、`package.json` 有變），確認有人檢查過。

審查者對照 Story 確認後，用「Create a merge commit」合併。

**PR 與 commit 都不要寫 `Closes #12`。** PR 開到 `develop` 時，GitHub 會忽略 PR 內文的 `Closes`，不會關閉 Issue，也不會建立連結。真正的風險在 commit message：寫在裡面的 `Closes`，會在 release 合併到 `main` 時一次關閉所有相關 Issue，跳過 PO 驗收。

### 8. 驗收（PO）

PO 先確認驗收測試全部通過（CI 通過），而且組員已經審查過 diff，再逐條核對驗收條件，並確認符合「完成標準」。全部符合就留言接受，再把卡片移到 Done，Issue 會自動關閉。不要直接關閉 Issue，直接關不會移動卡片。不符合就退回 In progress。

## 完成標準（Done Criteria）

Story 必須符合下列全部條件，才能移到 Done。

- 驗收條件逐條符合，PO 已留言接受。
- PR 經作者以外的組員審查 diff，並以「Create a merge commit」合併到 `develop`。
- AI 的使用已記錄到 Wiki 的「AI 使用紀錄」。agent PR 已貼 `agent-pr`，PR 留言附上 prompt 與對話紀錄。
- AI 起草的 UML 已由人修改；agent 寫的程式與測試已由人審查，有人能解釋每一行。
- 和 `docs/notes/product-spec.md`「品質要求」有關的 Story，設計或實作符合其中的一致性、安全與個資要求。
- 實作類 Story：依 `README.md` 的「本機啟動」步驟，在本機跑得起來。
- 實作類 Story：規格測試在實作之前 commit，之後沒有被 agent 修改或刪除。
- 實作類 Story：CI 全部通過。

## 測試與重構

期末要回報核心模組的覆蓋率與變異分數，比較人寫和 agent 寫的測試，並至少完成兩次重構。

### 期末階段和每張 Story 的順序

期末規格有兩處講到順序，容易看成互相矛盾：投影片 7 寫要走完「設計 → 實作 → 測試 → 重構」，投影片 3、4 又要求先寫測試再實作。投影片沒有明講兩者的關係，以下是本組的解讀；助教有不同說法時，以助教為準。

- 投影片 7 列的是整個專案要涵蓋的階段：期中做到需求與設計，期末接著做完實作、測試與重構。它不是每張 Story 的順序。
- 每張 Story 依投影片 4 的順序。投影片 7 的「測試」在這裡分成兩件事：實作前寫驗收測試當作規格，實作後檢查測試的品質。

| 每張 Story 的步驟（投影片 4） | 對應投影片 7 的階段 | 本文件的位置 |
|---|---|---|
| 決定 Story 與驗收條件 | 需求（期中完成） | 「單一 Story 流程」第 1 到 4 步 |
| 寫會失敗的驗收測試 | 測試：寫測試當作規格 | 第 6 步第 4、5 點 |
| agent 實作到測試通過 | 實作 | 第 6 步第 6、7 點 |
| 檢查測試品質：覆蓋率與變異分數 | 測試：檢查測試品質 | 「覆蓋率與變異分數」 |
| 人審查 diff，合併 | — | 第 7 步 |
| 之後一次做一個有名字的重構 | 重構 | 「壞味道與重構」 |

### 測試檔分類

人寫和 agent 寫的測試要放在不同檔案。agent 起草、人修改過的測試，也算 agent 寫的。

| 撰寫者 | 檔名 | 範例 |
|---|---|---|
| 人 | `test_human_<主題>.py` | `orders/test_human_rating.py` |
| agent | 其他測試檔，例如 `test_<主題>.py`、`tests.py` | `orders/test_rating.py` |

- 人寫的測試由人從頭寫，沒有讓 AI 起草或補完。agent 禁止建立或修改 `test_human_*.py`。
- 規格測試由人寫的，放 `test_human_<主題>.py`；由 agent 起草、人審查的，放 `test_<主題>.py`。agent 補的邊界情況測試放 `test_<主題>_edge.py`，不放進規格測試的檔案，「單一 Story 流程」第 7 步審查時才能單獨檢查規格測試。
- 本規則生效前的測試檔都沒有 `test_human_` 前綴，一律算 agent 寫的。其中如果有人從頭寫的測試，搬到 `test_human_<主題>.py`。
- Django 的 `manage.py test` 預設執行所有 `test*.py`，兩種檔名都會跑到。

### 覆蓋率與變異分數

- 核心模組是 `orders`。下單、出貨、取消、確認收貨與逾期處理的訂單狀態轉換都在這裡，錯了會直接影響買賣雙方。
- 覆蓋率用 coverage.py，變異分數用 mutmut。期末規格列出的 PIT、mutmut、Stryker 中，只有 mutmut 支援 Python。
- 分三次量：全部測試、只跑人寫的測試、只跑 agent 寫的測試。每次都記下覆蓋率與變異分數。
- 工具的安裝與設定另開一張技術工作 Issue，新增的套件由人檢查。量測的指令與結果貼在那張 Issue，報告從那裡取用。
- 投影片 4 把檢查變異分數放在審查之前。工具設定好之後，有改到 `orders` 的 PR 在合併前跑一次 mutmut，把分數貼在 PR；期末再依上面的方式量一次，給報告使用。

### 壞味道與重構

1. 找出至少 3 個壞味道，每個開一張技術工作 Issue，標題寫「壞味道：<名稱>」，內文寫出位置、要用的重構手法、範圍、不在範圍內與完成條件。壞味道與重構手法都用講義第 9 章的名稱。
2. 可以先請 agent 指出壞味道，由人決定處理哪幾個。
3. 至少 1 個由人用 IDE 的重構功能手動完成，至少 1 個交給 agent 完成。Issue 寫明由誰做、用什麼工具。
4. 一個 commit 只做一個有名字的重構，type 用 `refactor`，body 寫出重構手法的名稱。
5. 重構前後都執行 `uv run manage.py test`，兩次都要全部通過，結果貼在 PR。重構不改變行為，所以不修改測試；非改不可時（例如函式改名），在 PR 說明原因。
6. 報告要用的重構前後程式、手法名稱、diff，以及前後都通過的測試，都從這個 PR 取用。

## Sprint 固定節奏

11/8 前完成需求與架構制定。11/12 期中報告後改用新看板 Agile+AI Final，11/19 完成看板設定，11/27 起每個 Sprint 1 週。

| 日期 | 階段 | 目標 |
|---|---|---|
| 11/1–11/2 | Sprint 0 | 完成準備工作，起草 Story，由 PO 接受 |
| 11/3–11/5 | Sprint 1 | 細化 Story 並估點，完成使用案例圖、循序圖、訂單狀態圖 |
| 11/6–11/8 | Sprint 2 | 完成類別圖與架構決策，包含技術棧、模組切分與資料模型 |
| 11/10–11/11 | Sprint 3 | 見 Sprint 紀錄 [#40](https://github.com/cm4578/SE-2026/issues/40) |
| 11/27–12/03 | Sprint 4 | Sprint Planning 時決定，寫在 Sprint 紀錄 Issue |
| 12/04–12/10 | Sprint 5 | Sprint Planning 時決定，寫在 Sprint 紀錄 Issue |
| 12/11–12/17 | Sprint 6 | Sprint Planning 時決定，寫在 Sprint 紀錄 Issue |

### 會議紀錄

每個 Sprint 在 Sprint Planning 時開一張 Sprint 紀錄 Issue（見「單一 Story 流程」第 5 步），建立時貼 `sprint-record`，不放進看板：

1. 這個 Sprint 的所有會議，包括 Daily、臨時討論、Sprint Review 與 Retrospective，都在這張 Issue 留言。每則的標題寫日期和會議種類，例如「11/09 Daily」。
2. 會議中做的決定只寫題號與 Wiki 連結，內容寫在 Wiki 的「PO 決定」。
3. Sprint 結束時關閉這張 Issue，下一個 Sprint 再開一張新的。

### Daily（Sprint 第 2、4、6 天）

Daily 由排程先貼，SM 事後確認，見 Wiki「PO 決定」的 [Q81](https://github.com/cm4578/SE-2026/wiki/PO-%E6%B1%BA%E5%AE%9A#q81-daily-由排程先貼sm-事後確認)。排程不使用 AI，只讀取看板、分支與 PR，不移動卡片，也不改 Issue 與 PR。

1. 每人在對應 Issue 更新進度，並把看板卡片移到正確的狀態。排程依看板整理，卡片沒移，Daily 就會漏列。
2. 排程（`.github/workflows/daily.yml`）在 Sprint 第 2、4、6 天台北時間 09:17 左右，把 Daily 貼到本期 Sprint 紀錄 Issue。留言分成完成、進行中、開發活動、阻礙與 AI 幾段，另外列出 Sprint Goal 與進度。
3. SM 確認排程貼出的內容。有錯或需要修正時，在回覆中更正，不要改排程的留言，同一天重跑時可能被覆蓋。更正可以人工寫，也可以請 AI 起草，只要 SM 最後確認沒問題即可，見 [Q84](https://github.com/cm4578/SE-2026/wiki/PO-%E6%B1%BA%E5%AE%9A#q84-daily-的更正可以用-ai)。
4. SM 確認沒問題後回覆「已確認」，並補上阻礙。有阻礙或用了 AI 的人各自回覆。

排程找的是開著、貼了 `sprint-record`、標題含本期名稱（例如「Sprint 5 紀錄」）的 Issue，Sprint Goal 讀內文「Sprint Goal：」那一行，用範本開就符合。排程沒有貼出時，SM 到 Actions 手動執行「Daily 紀錄」，預設只預覽，取消勾選才會貼出。

### Sprint Review

向全組展示完成的 Story，由 PO 確認成果。未完成的卡由 PO 排進下一輪：Sprint 改成下一輪，Priority 與看板狀態不變，並列入下一輪的 Sprint 承諾。在 Sprint 紀錄 Issue 寫下本輪移到 Done 的張數，作為下一輪 Sprint Planning 的依據。

### Retrospective

統計 `ai-invented`、`ambiguous`、`missing` 的數量，以及 agent PR 被拒絕或合併前被修改的次數，討論原因並決定改進項目。下一輪把改進項目寫進新的 Sprint 紀錄 Issue。

## AI 使用範圍

Story 起草與檢查的工具是 Claude Opus 5.5、GPT Astra 6.2／Sol 6.2。實作、測試與重構使用的 agent 與模型，寫在每個 PR 的「AI 使用」段落與 Wiki「AI 使用紀錄」。不論使用哪個工具，都依下表區分：

| 可以交給 AI（產出必須由人檢查） | 禁止交給 AI |
|---|---|
| 依筆記起草候選 Story 與驗收條件 | 捏造筆記或規格書沒有的使用者、規則或數字 |
| 列出遺漏的邊界情況、錯誤流程與非功能需求 | 決定範圍與優先順序，例如 MVP 要做什麼 |
| 用 INVEST 檢查 Story，標出模糊用詞，拆分過大的 Story | 接受 Story，或判定是否通過驗收 |
| 起草 UML、建議拆分 Task、起草 Daily 的更正（排程本身不使用 AI，由 SM 最後確認） | 沒有人確認就 commit、push，或自動跑完整個流程 |
| 依規格測試實作 Story，只 commit 到自己的分支 | 核准或合併 PR、關閉 issue、把卡片移到 Done |
| 起草驗收測試（由人逐條審查）、補邊界情況的測試、說明測試為什麼失敗 | 修改或刪除規格測試來讓測試通過，或建立、修改 `test_human_*.py` |
| 重構前指出壞味道，依人指定的重構手法重構 | 沒有人檢查就新增套件 |
| 人同意後開 PR，整理 Sprint Review 的摘要 | 接收機密資料或個資 |

### 不採用 BMAD 的原因

組員在 11/04 討論後決定不使用 BMAD，安裝用的 PR #4 已關閉，留言寫明原因：

1. BMAD 的主流程是 product brief → PRD → 架構 → Epic 與 Story → sprint planning → 實作，必須先寫 PRD。這是先寫完整需求文件、再交給工程師的做法，和 Agile 由 PO 與開發者直接溝通需求不同。
2. 用來拆 Story 的 `bmad-create-epics-and-stories`，執行前必須先有 PRD 與架構文件。
3. 部分 skill 違反「AI 起草、人接受」：`bmad-build-auto` 全程不詢問人，最後會自動 commit；`bmad-retrospective` 由 AI 判定驗收結果；`bmad-sprint-planning` 會另外產生進度檔，和看板形成兩份進度。

## agent PR

期末要統計 agent PR 開了幾個、合併幾個、被拒絕幾個，以及最常見的拒絕原因。

- **定義**：變更內容主要由 agent 產生的 PR，人修改過也算。
- **標記**：開 PR 時貼上 `agent-pr` 標籤。
- **拒絕**：沒有合併就關閉的 agent PR 算拒絕。關閉時留言寫出原因。
- **合併前修改**：審查後要求修改、改完才合併的，在審查留言寫出原因，統計時另外計算。
- **過去的 PR**：本規則生效前的 PR，依 Wiki「AI 使用紀錄」補貼 `agent-pr`。
- **紀錄**：每個 agent PR 都要在 PR 留言附上 prompt 與對話紀錄，見「AI 使用紀錄」。

## AI 使用紀錄

每次使用 AI，都在 Wiki 的[「AI 使用紀錄」](https://github.com/cm4578/SE-2026/wiki/AI-使用紀錄)新增一列，直接在網頁上編輯。完整的 prompt 貼在對應 Issue 或 PR 的留言，「問了什麼」欄寫摘要並附上留言連結：

```markdown
| 日期 | 階段 | 工具／模型 | 問了什麼 | AI 產出 | 接受／拒絕及原因 | 核准者 | 時間 |
|---|---|---|---|---|---|---|---|
| 11/03 | 筆記轉 Story | <工具> / <模型> | 把訪談筆記轉成 Story | 6 條草稿 | 接受 4、修改 1、拒絕 1（付費功能為 AI 自行新增） | <PO 姓名> | 25 分鐘 |
```

agent PR 另外要留下對話紀錄，報告附錄會用到：

1. PR 合併或關閉前，用工具的匯出功能把對話紀錄匯出成文字檔。一個對話一個檔案，檔名用 PR 編號，例如 `PR89-1.txt`。
2. 移除個資與機密，例如 Email、本機路徑裡的使用者名稱、token。repo 是公開的，留言的附件任何人都看得到。
3. 在 PR 留言寫出主要的 prompt，並附上對話紀錄的檔案。
4. Wiki「AI 使用紀錄」的「問了什麼」欄附上這則留言的連結。

## 報告對照

| 作業要求 | 資料來源 |
|---|---|
| AI in our process 表 | Wiki「AI 使用紀錄」 |
| 審查發現的問題 | `ambiguous`、`missing`、`ai-invented` 標籤的 Issue；Wiki「PO 決定」 |
| 看板流程展示 | 期中：[軟體工程Agile Midterm](https://github.com/users/cm4578/projects/1)（已關閉）；期末：[Agile+AI Final](https://github.com/users/cm4578/projects/2)。兩者都用 Project 截圖、Issue、PR 連結 |
| 一個 Story 從測試到合併 | 看板卡片、規格測試的 commit、PR、審查留言與 merge commit |
| 覆蓋率與變異分數（人寫與 agent 寫的測試分開） | 量測用的技術工作 Issue，見「覆蓋率與變異分數」 |
| agent PR 的數量與拒絕原因 | 貼了 `agent-pr` 的 PR，以及關閉與審查的留言 |
| 重構前後 | 壞味道 Issue 與重構的 PR |
| 花費時間 | Wiki「AI 使用紀錄」的時間欄 |
| 一頁 AI Usage Log | 從 Wiki「AI 使用紀錄」精選，含一筆 AI 出錯的案例，以及省下或多花的時間 |
| 附錄：agent PR 的 prompt 與對話紀錄 | agent PR 留言的附件 |
| 組員分工表 | 角色表與 Issue 負責人 |