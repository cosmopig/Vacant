# AI agent 行為紀錄與檢視：市場與既有作法調查（2026-11-30）

> 範圍：只做調查，不含產品碼。本文所有來源的查閱日期都是 **2026-11-30**（台北時間），來源編號 `[S#]` 對應第 5 節的來源清單。
> 標記：**【官方】**＝官方文件或專案自己的 README／repo 寫的；**【推論】**＝本文作者根據查到的資料推出來的判斷，不是任何來源的原話。
> 「查不到」＝這次打開的官方頁面裡沒有找到；**不代表該產品沒有這個功能**。

---

## 1. 一頁結論

1. **有人做了，而且很多。** 「把 agent 的每一步記下來給人看」已是成熟市場：LangSmith、Langfuse、Phoenix、Braintrust、Laminar、Opik 都已針對 Claude Code／Codex／Cursor 等 coding agent 出了外掛或 OTel 接法，能把子 agent 的 span 掛在主 agent 的回合底下【官方，S20–S38】；社群也有十幾個直接讀 Claude Code JSONL 的本機 viewer【官方，S60–S67】；連「簽章＋雜湊鏈、竄改可察覺的 coding agent 紀錄」都已有 Tracekit、agent-capsule、perathos 等開源專案（多數在 2026 年才建立）【官方，S70–S74】。
2. **缺口不在「記不記得到」，在組合**：查到的平台都要求把資料送到一個伺服器（雲端或自架），竄改可察覺的部分查不到；而做竄改可察覺的專案重點在事後查核與合規匯出，即時的主／子 agent 訊息流呈現查不到；**沒有一家查到把「驗收結果（每一步有沒有根據、哪裡被退回、退回後改了什麼）」和行為紀錄放在同一條可查核的時間軸上**【推論，依第 2、3 節】。
3. **Vacant 最該做的**：零設定、純本機的「解碼器＋監控台」——直接讀四個 agent 已經在寫的掛鉤事件與轉錄檔，產出一份**小的、簽章成鏈的索引**（只存雜湊與指標，原始轉錄檔當外部備查檔），即時畫出主 agent↔子 agent↔工具的訊息流，並把 Vacant 自己的驗收／退回結果疊在同一條時間軸上；再提供「匯出成 OTel GenAI span」讓既有平台能讀【推論】。
4. **Vacant 最不該做的**：再做一個通用的 LLM 可觀測性平台（成本圖表、prompt 管理、評測實驗、雲端多租戶）——這是 LangSmith／Langfuse／Phoenix 等十幾家已經在打的戰場；也不該把「簽章雜湊鏈」當成賣點本身，因為已有專案做了，Vacant 的差異必須是「紀錄和驗收綁在一起、在交給人之前改好」【推論】。

---

## 2. 比較表

欄位說明：「接法」＝SDK 埋點／代理層（proxy、gateway）／讀現成轉錄檔／hook（含 agent 外掛）／原生 OTel 匯出。「CLI coding agent／本機小模型」欄只寫官方頁面明列的。

### 2.1 LLM／agent 可觀測性平台

| 產品 | 類型 | 開源與授權 | 怎麼接上 agent | 是否即時 | 子 agent↔agent 訊息 | 完整性保護（簽章／雜湊鏈） | 離線本機 | 紀錄體積的處理 | CLI coding agent／本機小模型 | 來源 |
|---|---|---|---|---|---|---|---|---|---|---|
| LangSmith | 平台 | SDK：MIT（舊 SDK repo 已封存、已拆分）；平台本體授權查不到；自架列在 Enterprise 方案 | SDK 埋點；OTel 端點；Claude Code 外掛（hook） | 查不到 | 有：Codex／Cursor 追蹤頁寫到 subagent threads；有 Trajectory view | 查不到 | 自架需 Enterprise；純離線查不到 | 取樣率設定；base trace 保留 14 天、extended 180 天；免費 5k base traces／月 | Claude Code、Codex、Cursor（官方頁）；本機小模型查不到 | S20–S23 |
| Langfuse | 平台 | 核心 MIT；`ee/` 目錄另有授權 | SDK 埋點；OTel；Claude Code 用 Stop hook 讀轉錄檔；AI Gateway（beta，代理層） | 查不到 | Agent graph（Aggregated／Expanded 兩種 DAG） | 查不到（Audit logs 記的是組織內操作，不是 trace 內容的雜湊鏈） | 可自架；Langfuse Lite（beta）單一行程＋SQLite、免帳號 | client 端取樣 `sample_rate`；base64 媒體抽出存物件儲存、trace 留參照（單檔預設上限 1 GB）；保留期可設，最低 3 天；Cloud 方案以 units 計價（Core 超量 $8／100k units） | Claude Code（hook）；Gateway 列 Codex／OpenCode／Pi；本機小模型查不到 | S24–S31 |
| Arize Phoenix | 平台 | Elastic License 2.0 | OpenInference／OTel；Claude Code 外掛（hook） | 查不到 | 有：subagent span 巢狀在觸發它的回合底下，可在 session view 看 | 查不到 | 可本機、容器、自架 | 預設無限期保留；自架可設保留天數 | 官方列 Claude Code、Codex、Copilot、Gemini CLI、OpenCode 等；本機小模型查不到 | S32–S34 |
| Helicone | 平台 | Apache-2.0 | 代理層（Claude Code 改 `ANTHROPIC_BASE_URL`）；session 用 header 標路徑 | 查不到 | 用 `Helicone-Session-Path` 路徑語法表示父子關係；agent 間訊息呈現查不到 | 查不到 | 可自架（Docker／K8s） | Context editing（清掉舊 tool use／thinking）是給模型上下文用，不是紀錄體積；紀錄保留查不到 | Claude Code、Codex（官方列整合）；本機小模型查不到 | S35–S37 |
| Braintrust | 平台 | SDK：Apache-2.0；平台授權查不到 | Claude Code 外掛（hook）或原生 OTel；多種 agent SDK 埋點 | 查不到 | 有：subagent span 掛在啟動它的回合下，輸出欄放子 agent 交回的報告 | 查不到 | 查不到 | 查不到 | Claude Code、Codex、Pi SDK、Cursor SDK；本機小模型查不到 | S38–S39 |
| W&B Weave | 平台 | Apache-2.0 | SDK 埋點；OTLP 匯入端點 | 查不到 | Threads／turns 分組；子 agent 呈現查不到 | 查不到 | 查不到 | 查不到 | 查不到 | S40–S41 |
| AgentOps | 平台 | MIT | SDK 埋點（框架整合） | 查不到 | Session Waterfall（LLM 呼叫、動作、工具、錯誤的時間軸）；子 agent 查不到 | 查不到 | 有自架文件 | 查不到 | 查不到 | S42 |
| Laminar | 平台 | Apache-2.0 | SDK；Claude Code／Codex／Pi／OpenCode 外掛 | **有**：Live tracing，span 結束就出現；預設批次送出會有延遲 | 有：每回合 trace 含 subagent；debugger 把子 agent 收成卡片 | 查不到 | 可自架 | 以壓縮後 GB 計量：Free 1 GB、Pro 3 GB、Scale 100 GB；Pro 超量 $2／GB | Claude Code、Codex、Pi、OpenCode、OpenHands；本機小模型查不到 | S43–S46 |
| Opik（Comet） | 平台 | Apache-2.0 | Claude Code 原生 OTel（beta）；Codex 原生 OTel；Cursor 擴充套件；SDK | 查不到 | Agent graph（LangGraph、ADK、手動）；coding agent 的子 agent 呈現查不到 | 查不到 | Python SDK 斷網時暫存本機 SQLite、恢復後重送（不是離線檢視）；自架查不到 | 表格截斷顯示（UI 偏好）；Codex 只收內部 span、不含內容 | Claude Code、Cursor、Copilot、Codex；本機小模型查不到 | S47–S51 |
| OpenLLMetry／Traceloop | 平台＋SDK | Apache-2.0 | SDK 埋點（OTel 擴充） | 查不到 | 查不到 | 查不到 | 有自架／混合部署文件 | 查不到 | 查不到 | S52–S53 |
| Datadog LLM Observability | 平台 | 商業服務；開源授權查不到 | SDK；接受 OTel GenAI semconv（v1.37+） | 查不到 | Execution Graph：多 agent 以 span link 連線呈現資料流 | 查不到 | 查不到 | 查不到 | Claude Code 專頁查不到（網址 404） | S54–S55 |
| Honeycomb | 平台（通用） | 商業服務；開源授權查不到 | OTel | 查不到 | 查不到（無專門 agent 檢視） | 查不到 | 查不到 | 每個 span 算一個事件（150 span＝150 事件）；Refinery 取樣；可封存到 S3 再回灌 | 查不到 | S56–S57 |

### 2.2 標準

| 標準 | 類型 | 開源與授權 | 怎麼接上 agent | 是否即時 | 子 agent↔agent 訊息 | 完整性保護 | 離線本機 | 紀錄體積 | CLI coding agent／本機小模型 | 來源 |
|---|---|---|---|---|---|---|---|---|---|---|
| OTel GenAI semantic conventions | 標準 | Apache-2.0 | 由 agent／框架埋點產生 span／event／metric | 取決於匯出器 | 有 `invoke_agent`、`invoke_workflow`、`execute_tool`、A2A span 定義；`gen_ai.conversation.id` 串起巢狀 span | 規格未涵蓋（查不到） | 格式本身不限 | 內容（指令、輸入、輸出）預設不捕捉，可 opt-in 放屬性，或**存外部、span 只留參照** | 不限 agent；本機小模型查不到 | S1–S3 |
| — 穩定度 | | | | | | | | GenAI 整體與 agent span、MCP 都是 **Development**（尚未穩定） | | S2–S4 |
| OpenTelemetry MCP 約定 | 標準 | Apache-2.0 | MCP 請求以 `params._meta` 帶 `traceparent`／`tracestate`／`baggage` | 取決於匯出器 | MCP client↔server 呼叫可串成同一 trace | 查不到 | 不限 | 查不到 | 查不到 | S4 |
| MCP logging | 標準 | 查不到（本次未查授權） | server 宣告 `logging` capability，以 `notifications/message` 送結構化日誌；client 用 `logging/setLevel` | 是（通知型） | 規格未涵蓋 | 查不到 | 不限 | 只有等級過濾（RFC 5424 等級） | 不限 | S5 |
| OpenInference | 標準 | Apache-2.0 | OTel 埋點套件 | 取決於匯出器 | 查不到（規格頁本次 404） | 查不到 | 不限 | 查不到 | 查不到 | S6 |

### 2.3 coding agent 內建紀錄與檢視

| 產品 | 類型 | 開源與授權 | 怎麼接上 | 是否即時 | 子 agent↔agent 訊息 | 完整性保護 | 離線本機 | 紀錄體積 | CLI／本機小模型 | 來源 |
|---|---|---|---|---|---|---|---|---|---|---|
| Claude Code | agent 內建 | 查不到（本次未查） | 本機 JSONL 轉錄檔（`<設定目錄>/projects/<編碼路徑>/*.jsonl`）；hooks（command／HTTP／MCP／prompt／agent）；OTel metrics／events，traces 為 beta | hook 是事件當下觸發；traces 匯出間隔預設 5000 ms；官方註明轉錄檔非同步寫入、可能落後 | 有：子 agent 轉錄檔另存 `subagents/agent-<id>.jsonl`；hook 帶 `agent_id`／`agent_type`；`SubagentStart`／`SubagentStop`；OTel 子 agent span 巢狀在父 `claude_code.tool` 下 | 查不到（純文字 JSONL） | 是（轉錄檔在本機） | 轉錄檔預設 30 天清理（`cleanupPeriodDays`）；OTel 工具內容預設 60 KB 截斷；原始 API body 可寫到檔案、事件只留 `body_ref` | CLI 本身；本機小模型查不到 | S7–S11 |
| OpenAI Codex CLI | agent 內建 | Apache-2.0 | `history.jsonl`；session rollout 檔；`codex exec --json` JSONL 事件流；hooks；OTel（預設關） | `exec --json` 串流事件；hook 事件當下 | hooks 有 `SubagentStart`／`SubagentStop`；OTel `codex.agent_response` 涵蓋主 agent 與子 agent | 查不到 | 是 | `history.max_bytes`（超過丟最舊）；`tool_output_token_limit`；`--ephemeral` 不落地 | CLI；本機小模型查不到 | S12–S15 |
| OpenCode | agent 內建 | MIT | plugin、server API、sessions | 查不到 | 查不到（官方文件本次未找到子 session 的呈現說明） | 查不到 | 是（本機） | 查不到；分享頁文件本次 404 | CLI／TUI；本機小模型查不到 | S16 |
| pi | agent 內建 | MIT | JSONL session 檔；extensions；RPC／JSON 模式 | 查不到 | 預設不含子 agent（README 寫明略過 sub-agents，可用擴充補）；session 以 `id`／`parentId` 成樹，是對話分支不是子 agent | 查不到 | 是 | 查不到（刪檔即刪 session） | CLI；文件有 llama.cpp 頁 | S17–S18 |
| Cursor | agent 內建 | 查不到 | Agent hooks：`sessionStart/End`、`pre/postToolUse`、`subagentStart/Stop`、shell／MCP 前後、`afterAgentResponse`、`stop` | hook 事件當下 | hooks 有子 agent（Task tool）生命週期 | 查不到 | 查不到 | 查不到 | 查不到 | S19 |
| Aider | agent 內建 | Apache-2.0 | `--chat-history-file`（Markdown）、`--input-history-file`、`--llm-history-file`、`--restore-chat-history` | 查不到 | 不適用（單 agent） | 查不到 | 是 | 查不到 | CLI；本機小模型查不到 | S58 |
| Cline | agent 內建 | Apache-2.0 | Checkpoints：每次工具使用後把工作區 commit 到另一個 shadow git repo | 查不到 | 查不到 | 查不到（git commit 有雜湊，但官方未把它定位為竄改可察覺紀錄） | 是 | 查不到 | 查不到 | S59 |
| Roo Code | agent 內建 | Apache-2.0；repo 已封存 | 查不到 | 查不到 | 查不到 | 查不到 | 查不到 | 查不到 | 查不到 | S59a |
| Devin | agent 內建（雲端） | 商業服務 | 內建（Progress 分頁整合 IDE／Browser／Shell／Side Chat；Shell 有指令歷史與輸出預覽） | 有：看得到進行中的工作 | 查不到 | 查不到 | 否（雲端服務）【推論】 | 查不到 | 查不到 | S68 |
| SWE-agent | agent 內建 | MIT | `.traj` JSON（thought／action／observation）；`sweagent inspect`（CLI）與 `sweagent inspector`（網頁） | 否（事後檢視） | 不適用 | 查不到 | 是 | 查不到 | 查不到 | S69 |
| OpenHands | agent 內建 | MIT（主 repo）；trajectory-visualizer 授權查不到 | CLI `--headless --json` 串流 JSONL 事件；trajectory-visualizer 上傳軌跡畫時間軸 | `--json` 串流 | 查不到 | 查不到 | CLI 本機；visualizer 需 GitHub 驗證 | 查不到 | 查不到 | S69a–S69b |

### 2.4 社群 session viewer

| 專案 | 類型 | 授權 | 接法 | 即時 | 子 agent | 完整性 | 離線本機 | 體積 | 支援 agent | 來源 |
|---|---|---|---|---|---|---|---|---|---|---|
| daaain/claude-code-log | 社群工具 | MIT | 讀現成轉錄檔 → HTML／Markdown／JSON，另有 TUI | 查不到 | 查不到 | 查不到 | 是 | 查不到 | Claude Code | S60 |
| simonw/claude-code-transcripts | 社群工具 | Apache-2.0 | 讀轉錄檔 → 分頁 HTML | 否 | 查不到 | 查不到 | 是 | 分頁 | Claude Code | S61 |
| d-kimuson/claude-code-viewer | 社群工具 | MIT | 讀轉錄檔＋Agent SDK 的網頁客戶端 | 有：real-time conversation log viewing | 查不到 | 查不到 | 是（本機網頁） | 查不到 | Claude Code | S62 |
| disler/claude-code-hooks-multi-agent-observability | 社群工具 | 查不到 | hook → HTTP POST → Bun → SQLite → WebSocket → Vue | 有 | 有（多 agent 為主題） | 查不到 | 是 | 查不到 | Claude Code | S63 |
| jhlee0409/omnilogue | 社群工具 | MIT | 讀本機現成歷史（桌面 app＋可選自架 WebUI） | 查不到 | 查不到 | 查不到 | 是 | 查不到 | Claude Code、Codex CLI、Cursor、Copilot 等 | S64 |
| chiphuyen/sniffly | 社群工具 | MIT | 讀轉錄檔 → 用量統計、錯誤分類、分享 | 查不到 | 查不到 | 查不到 | 是 | 查不到 | Claude Code | S65 |
| ccusage | 社群工具 | MIT | 讀轉錄檔 → 用量／費用 | 查不到 | 查不到 | 查不到 | 是 | 查不到 | Claude Code | S66 |
| withLinda/claude-JSONL-browser | 社群工具 | 查不到 | 讀 JSONL → Markdown | 查不到 | 查不到 | 查不到 | 查不到 | 查不到 | Claude Code | S67 |

### 2.5 竄改可察覺的 agent 紀錄與通用完整性元件

| 專案 | 類型 | 授權 | 接法 | 即時 | 子 agent | 完整性保護 | 離線本機 | 體積 | 支援 agent | 來源 |
|---|---|---|---|---|---|---|---|---|---|---|
| Cygnux-Labs/Tracekit | 社群工具（2026-09 建立，約 978 星） | MIT | SDK／hook／gateway；README 另寫可直接指向 Claude Code 既有紀錄、免安裝 | 查不到 | 查不到 | 有：agent 碰不到的簽章者把呼叫／決定／結果簽進雜湊鏈；遺失事件記成簽章過的缺口；見證者共簽（實驗） | 有：每次執行匯出一個 `.tkb`，瀏覽器離線查核 | 查不到 | Claude Code、Codex CLI、Cursor、Gemini CLI＋多種 SDK | S70 |
| quantumpipes/agent-capsule | 社群工具（2026-05 建立） | Apache-2.0 | hook（Claude Code `Stop`／`SessionEnd`；Codex `notify`） | 否（回合／結束時封存）【推論，依接法】 | 查不到 | 有：每個動作一個 capsule，SHA3-256＋Ed25519＋鏈結 | 有：瀏覽器離線查核 | 查不到 | Claude Code、Cursor、Codex、Cline | S71 |
| perathos-protocol/perathos | 社群工具（2026-05 建立） | MIT | hook（Claude Code、Cursor）；MCP 錄製代理 | 查不到 | 查不到 | 有：每次工具呼叫一筆雜湊鏈收據，**只存參數與結果的雜湊、不存內容**；每回合 Ed25519 簽 checkpoint；RFC 3161 時戳 | 有：證據包可在瀏覽器查核 | 收據只存雜湊（體積小）【官方】 | Claude Code、Cursor、MCP client | S72 |
| somoore/agentprov | 社群工具（2026-06 建立） | Apache-2.0 | 包住 agent 行程 | 查不到 | 查不到 | 有：雜湊鏈＋心跳（偵測中途斷訊）＋ed25519 | 是 | 查不到 | Claude Code、Codex | S73 |
| cipherxsniper/agentproof | 函式庫（2026-08 建立） | MIT | SDK（`sign_event`） | 查不到 | 查不到 | 有：Ed25519＋SHA-256 前一筆雜湊；README 明寫**不查核事件內容是否屬實** | 是 | 查不到 | 不限 | S74 |
| in-toto attestation | 標準 | Apache-2.0 | 產生 attestation（有 `runtime-trace`、`test-result`、`provenance`、`vsa` 等 predicate） | 不適用 | 不適用 | 有：簽章 attestation；runtime-trace 的用途是供應鏈步驟（如建置）的系統事件，不是 agent | 是 | 查不到 | 用在 agent 紀錄的案例查不到 | S75–S76 |
| Sigstore Rekor | 元件 | Apache-2.0【推論：依 Sigstore 專案慣例，未逐檔查】 | 寫入透明日誌 | 不適用 | 不適用 | 有：append-only 透明日誌、inclusion proof，稽核者可監看一致性 | 公共實例需網路；可自架 | 只存中繼資料 | 用在 agent 紀錄的案例查不到 | S77 |
| google/trillian | 元件 | Apache-2.0 | 透明日誌（Merkle tree）後端 | 不適用 | 不適用 | 有 | 可自架 | 查不到 | 用在 agent 紀錄的案例查不到 | S78 |
| sigstore/model-transparency | 元件 | Apache-2.0 | 模型檔簽章 | 不適用 | 不適用 | 有（對模型檔，不是行為紀錄） | 是 | 不適用 | 不適用 | S79 |

---

## 3. 缺口分析（七項）

程度用語：**完整**＝官方明寫且是主打功能；**部分**＝有但有條件（beta、需設定、只涵蓋一部分）；**查不到**。

| 項目 | 已做到的 | 程度 | 觀察【推論】 |
|---|---|---|---|
| 即時 | Laminar Live tracing（S44）；disler 的 WebSocket 面板（S63）；claude-code-viewer（S62）；Devin Progress（S68）；Codex `exec --json`、OpenHands `--json` 串流（S14、S69a）；Claude Code OTel traces 5 秒匯出（S7） | Laminar／disler 完整；Claude Code traces 是 beta 需環境變數 | 即時本身不稀有；稀有的是「即時＋本機＋不改設定」。Claude Code 官方註明轉錄檔會落後，所以即時要靠 hook，不能只靠讀轉錄檔 |
| 子 agent 溝通 | Phoenix、Braintrust、Laminar 把 subagent span 掛在父回合下（S33、S38、S43）；LangSmith Codex／Cursor subagent threads（S20）；Datadog 用 span link 畫多 agent 資料流（S54）；Langfuse agent graph（S26）；Claude Code 子 agent 轉錄檔與 OTel 巢狀（S7、S9） | 部分 | 查到的呈現多是「父子樹」：子 agent 是父回合底下的一個 span，輸出欄放它交回的報告。**主 agent 交給子 agent 的任務文字、子 agent 回報、主 agent 據此做的下一步**畫成雙向訊息流的，只有 Datadog 的 span-link 資料流較接近，而它需要埋點者自己加 link |
| 本機離線 | 社群 viewer 全部本機（S60–S66）；Langfuse Lite（beta）（S30）；Phoenix 本機（S32）；Tracekit／agent-capsule／perathos 離線查核（S70–S72） | 社群工具完整、平台部分 | 平台的「本機」多半是「自己架一套伺服器」（Docker／K8s），不是單一檔案、裝完即用 |
| 竄改可察覺 | Tracekit、agent-capsule、perathos、agentprov、agentproof（S70–S74） | 完整（但都是年輕專案，除 Tracekit 外星數個位數） | 主流可觀測性平台查不到；Langfuse 的不可變 audit log 記的是組織操作（S31）。這一項 Vacant 已有（`logbook.py` 簽章雜湊鏈），但**已不是獨有** |
| 體積小 | perathos 只存雜湊不存內容（S72）；OTel 建議內容存外部只留參照（S3）；Claude Code `body_ref`、60 KB 截斷（S7）；Langfuse 媒體外部化（S28）；Codex `history.max_bytes`（S12）；取樣（LangSmith、Langfuse、Honeycomb） | 部分 | **每一步幾個位元組，沒有任何一家公開**。公開的只有計價單位：Laminar 壓縮後 GB（S46）、Honeycomb 一 span 一事件（S56）、Langfuse units（S29）、LangSmith trace 數（S23） |
| 不用改 agent 程式（零設定） | 社群 viewer 讀現成轉錄檔（S60–S66）；Tracekit README 寫可直接指向 Claude Code 紀錄（S70）；omnilogue 跨多個 agent 讀本機歷史（S64） | 部分 | 平台的 coding agent 接法都要「裝外掛＋登入／API key＋設定端點」或設環境變數（S21、S24、S43、S48）。讀轉錄檔的 viewer 零設定，但只能事後看、多半只支援 Claude Code |
| 和驗收結果綁在一起 | 平台有評分／評測：Opik threads 可打分與標註（S47）、Laminar debugger 的 eval card（S45）、Braintrust／LangSmith 評測 | 查不到（以本題定義） | 查到的評測是「對輸出打分」，和 coding agent 的 session 是兩條資料；perathos 的 guard 是動作前人工前置條件（S72）、Tracekit 簽的是政策決定（S70）。**「agent 說做完時逐步查核、退回、改好後再交」的結果寫進同一條鏈並在同一個畫面看，查不到** |

---

## 4. 可借用的東西

| 可借用 | 怎麼用 | 代價【推論，除非另註】 |
|---|---|---|
| OTel GenAI span（`invoke_agent`／`execute_tool`／`gen_ai.conversation.id`）匯出 | 把 Vacant 的本機紀錄**選擇性**匯出成 OTLP，Phoenix、Langfuse、Datadog、Opik、LangSmith 都能讀（S2、S24、S32、S47、S54） | 規格仍是 Development【官方，S2】，屬性名稱會變；Datadog 需 `OTEL_SEMCONV_STABILITY_OPT_IN` 才吃新版【官方，S54】；span 樹表達不了「被退回、改好再交」這類 Vacant 語意，只能塞成自訂屬性或 event；匯出後簽章鏈不跟著過去 |
| OTel「內容存外部、只留參照」 | 鏈上只存每一步的雜湊、長度、指向原始轉錄檔位移的指標；原始轉錄檔當外部備查 | 原始轉錄檔被 agent 自己清掉（Claude Code 預設 30 天【官方，S10】）時，參照會斷；需要另存或在鏈上記「備查檔已過期」 |
| Claude Code／Codex／Cursor 原生 hooks（含 `SubagentStart/Stop`） | 即時事件來源；Vacant 已在用 | 各家事件欄位不同、會改版；Cursor 的 hooks 授權與穩定度查不到 |
| Claude Code 原生 OTel traces | 拿到官方的主／子 agent span 樹與 `agent_id`／`parent_agent_id`（S7） | beta、需設環境變數（和零設定衝突，除非安裝器代設，而這會碰使用者設定）；內容預設遮蔽 |
| Codex `exec --json`、OpenHands `--json` 事件流 | `vacant do`（headless）路徑的即時來源 | 只涵蓋 headless；互動 TUI 仍要靠 hook |
| pi 的 `id`／`parentId` 樹狀 session 格式 | 對話分支的呈現方式可參考 | 是分支不是子 agent，不能混用 |
| perathos 的「只存雜湊、不存內容」收據＋每回合簽 checkpoint | 體積小、隱私好 | 備查時要回頭找原始內容；內容不在就只能說「雜湊對不上／找不到」 |
| Tracekit／agent-capsule 的「單一匯出檔＋瀏覽器離線查核頁」 | 交件時附一個可離線查核的檔案 | 它們已經做了，Vacant 再做只是跟上，不是差異 |
| in-toto attestation（`test-result`、`vsa` predicate） | 把驗收結果包成標準格式的簽章聲明，讓外部工具能讀 | 現成 predicate 是供應鏈用語，用在 agent 紀錄的案例查不到；要自訂 predicate 才裝得下「哪一步被退回」 |
| Sigstore Rekor／Trillian 透明日誌 | 把鏈頭定期寫進透明日誌，讓第三方能查一致性 | 公共實例要網路（和離線衝突）、會公開中繼資料；自架 Trillian 太重，違反「安裝最小」 |
| RFC 3161 時戳（perathos） | 讓鏈頭有外部時間 | 需要網路與第三方時戳服務 |
| Langfuse Lite／Phoenix 本機版當外部 viewer | 不自己做通用 trace UI，需要時匯出給它們看 | Langfuse Lite 是 beta【官方，S30】；Phoenix 是 ELv2【官方，S34】 |

---

## 5. 來源清單（查閱日期皆 2026-11-30）

類型欄：**官方**＝官方文件或專案自己的 repo／README；**repo 中繼資料**＝以 GitHub API 讀到的授權、建立日期、星數。

| # | 來源 | 類型 | 支撐的論斷 |
|---|---|---|---|
| S1 | https://github.com/open-telemetry/semantic-conventions-genai | 官方 | GenAI semconv 已移到獨立 repo；Apache-2.0；含 spans／metrics／events、MCP |
| S2 | https://github.com/open-telemetry/semantic-conventions-genai/tree/main/docs | 官方 | 整體與 agent span 狀態為 Development；`invoke_agent`／`invoke_workflow`／`execute_tool`／A2A；`gen_ai.conversation.id` |
| S3 | 同 S2（content capture 段） | 官方 | 內容預設不捕捉；可 opt-in；或存外部只留參照 |
| S4 | 同 S2（MCP 約定） | 官方 | MCP 約定為 Development；`params._meta` 帶 `traceparent` |
| S5 | https://modelcontextprotocol.io/specification/2025-11-25/server/utilities/logging | 官方 | MCP logging：`logging` capability、`notifications/message`、`logging/setLevel`、RFC 5424 等級 |
| S6 | https://github.com/Arize-ai/openinference | 官方 | OpenInference 是 OTel 埋點；Apache-2.0；規格頁本次取不到 |
| S7 | https://code.claude.com/docs/en/monitoring-usage | 官方 | OTel metrics／events／beta traces；5000 ms；60 KB 截斷；`body_ref`；子 agent span 巢狀、`agent_id`／`parent_agent_id`；`TRACEPARENT` 繼承 |
| S8 | https://code.claude.com/docs/en/hooks | 官方 | hook 類型；`SubagentStart`／`SubagentStop`；`agent_id`／`agent_type`；`transcript_path` 非同步寫入可能落後 |
| S9 | https://code.claude.com/docs/en/sub-agents | 官方 | 子 agent 轉錄檔另存 `subagents/agent-<id>.jsonl`；`/tasks` 檢視 |
| S10 | https://code.claude.com/docs/en/data-usage | 官方 | 本機轉錄檔預設保留 30 天、`cleanupPeriodDays` |
| S11 | https://code.claude.com/docs/en/agent-sdk/sessions | 官方 | 轉錄檔位置；`listSessions()`／`getSessionMessages()` 可做 viewer |
| S12 | https://developers.openai.com/codex/config-reference | 官方 | `history.jsonl`、`history.persistence`、`history.max_bytes`、`tool_output_token_limit` |
| S13 | https://developers.openai.com/codex/hooks | 官方 | Codex hooks 含 `SubagentStart`／`SubagentStop` |
| S14 | https://developers.openai.com/codex/noninteractive | 官方 | `codex exec --json` 事件類型；`--ephemeral` |
| S15 | https://developers.openai.com/codex/config-advanced | 官方 | OTel 預設關；`codex.agent_response` 涵蓋子 agent |
| S16 | https://opencode.ai/docs/server/ ；https://github.com/anomalyco/opencode | 官方／repo 中繼資料 | OpenCode server API；MIT；分享頁 https://opencode.ai/docs/share/ 本次取不到 |
| S17 | https://github.com/earendil-works/pi | 官方／repo 中繼資料 | MIT；預設不含子 agent；可擴充 |
| S18 | https://github.com/earendil-works/pi/blob/main/packages/coding-agent/docs/session-format.md | 官方 | JSONL；`id`／`parentId` 樹；文件目錄含 llama-cpp |
| S19 | https://cursor.com/docs/agent/hooks | 官方 | Cursor hooks 事件清單含 `subagentStart`／`subagentStop` |
| S20 | https://docs.langchain.com/langsmith/trace-with-codex ；https://docs.langchain.com/langsmith/trace-with-cursor ；https://docs.langchain.com/langsmith/view-traces | 官方 | subagent threads；Trajectory view |
| S21 | https://docs.langchain.com/langsmith/trace-claude-code | 官方 | Claude Code 外掛；每則訊息一個 trace、依 session 分組 |
| S22 | https://docs.langchain.com/langsmith/trace-with-opentelemetry ；https://docs.langchain.com/langsmith/sample-traces | 官方 | OTLP 端點；取樣 |
| S23 | https://www.langchain.com/pricing ；https://github.com/langchain-ai/langsmith-sdk | 官方／repo 中繼資料 | base 14 天／extended 180 天；免費 5k；自架在 Enterprise；舊 SDK repo 封存 |
| S24 | https://langfuse.com/integrations/developer-tools/claude-code | 官方 | Stop hook 讀轉錄檔 |
| S25 | https://langfuse.com/integrations/developer-tools/claude-code-gateway | 官方 | AI Gateway（beta） |
| S26 | https://langfuse.com/docs/observability/features/agent-graphs | 官方 | Aggregated／Expanded agent graph |
| S27 | https://langfuse.com/docs/observability/features/sampling | 官方 | client 端取樣 |
| S28 | https://langfuse.com/docs/observability/features/multi-modality | 官方 | 媒體外部化、1 GB 上限 |
| S29 | https://langfuse.com/docs/administration/data-retention ；https://langfuse.com/pricing | 官方 | 保留期最低 3 天；units 計價 |
| S30 | https://langfuse.com/docs/langfuse-lite ；https://langfuse.com/self-hosting | 官方 | Lite（beta，SQLite、免帳號）；自架 |
| S31 | https://langfuse.com/docs/administration/audit-logs ；https://github.com/langfuse/langfuse/blob/main/LICENSE | 官方 | Audit logs 為組織操作紀錄；核心 MIT、ee 另授權 |
| S32 | https://arize.com/docs/phoenix | 官方 | 本機／容器／自架 |
| S33 | https://arize.com/docs/phoenix/integrations/coding-agents/claude-code | 官方 | Claude Code 外掛；subagent 巢狀；session view |
| S34 | https://arize.com/docs/phoenix/settings/data-retention ；https://github.com/Arize-ai/phoenix | 官方／repo 中繼資料 | 預設無限期；ELv2 |
| S35 | https://docs.helicone.ai/integrations/anthropic/claude-code | 官方 | 以 `ANTHROPIC_BASE_URL` 走代理 |
| S36 | https://docs.helicone.ai/features/sessions | 官方 | Session-Id／Session-Path |
| S37 | https://docs.helicone.ai/getting-started/self-host/overview ；https://github.com/Helicone/helicone | 官方／repo 中繼資料 | 自架；Apache-2.0 |
| S38 | https://docs.braintrust.dev/integrations/developer-tools/claude-code | 官方 | 外掛或 OTel；subagent 掛在回合下、輸出放回報 |
| S39 | https://github.com/braintrustdata/braintrust-sdk | repo 中繼資料 | SDK Apache-2.0 |
| S40 | https://weave-docs.wandb.ai/guides/tracking/threads ；https://weave-docs.wandb.ai/guides/tracking/otel | 官方 | threads；OTLP 匯入 |
| S41 | https://github.com/wandb/weave | repo 中繼資料 | Apache-2.0 |
| S42 | https://docs.agentops.ai/v2/usage/dashboard-info ；https://github.com/AgentOps-AI/agentops | 官方／repo 中繼資料 | Session Waterfall；自架文件；MIT |
| S43 | https://laminar.sh/docs/integrations/claude-code | 官方 | Claude Code 外掛；含 subagent；自架可用 |
| S44 | https://laminar.sh/docs/platform/live-tracing | 官方 | Live tracing；批次延遲 |
| S45 | https://laminar.sh/docs/debugger/introduction | 官方 | record／replay；子 agent 卡片；eval card |
| S46 | https://laminar.sh/docs/platform/usage-limits ；https://github.com/lmnr-ai/lmnr | 官方／repo 中繼資料 | 壓縮後 GB 計量與方案數字；Apache-2.0 |
| S47 | https://www.comet.com/docs/opik/integrations/coding-agents | 官方 | 各 coding agent 接法與內容捕捉 |
| S48 | https://www.comet.com/docs/opik/integrations/claude-code | 官方 | 原生 OTel（beta） |
| S49 | https://www.comet.com/docs/opik/tracing/advanced/log_agent_graphs | 官方 | Agent graph 支援框架 |
| S50 | https://www.comet.com/docs/opik/tracing/advanced/offline_fallback ；https://www.comet.com/docs/opik/administration/workspace-settings/workspace_preferences | 官方 | 斷網暫存 SQLite 重送；表格截斷 |
| S51 | https://github.com/comet-ml/opik | repo 中繼資料 | Apache-2.0 |
| S52 | https://github.com/traceloop/openllmetry | 官方／repo 中繼資料 | OTel 擴充；Apache-2.0 |
| S53 | https://www.traceloop.com/docs | 官方 | 自架／混合部署；sessions／threads |
| S54 | https://docs.datadoghq.com/llm_observability/instrumentation/otel_instrumentation/ | 官方 | 接受 OTel GenAI semconv v1.37+；Execution Graph（span link） |
| S55 | https://docs.datadoghq.com/llm_observability/monitoring/agent_monitoring/ | 官方 | Agent Monitoring 頁存在；Claude Code 專頁 404 |
| S56 | https://docs.honeycomb.io/get-started/manage-costs/how-honeycomb-calculates-usage | 官方 | 一 span 一事件 |
| S57 | https://docs.honeycomb.io/llms.txt | 官方 | Refinery 取樣、封存回灌、MCP |
| S58 | https://aider.chat/docs/config/options.html ；https://github.com/Aider-AI/aider | 官方／repo 中繼資料 | history 選項；Apache-2.0 |
| S59 | https://docs.cline.bot/features/checkpoints ；https://github.com/cline/cline | 官方／repo 中繼資料 | shadow git checkpoints；Apache-2.0 |
| S59a | https://github.com/RooCodeInc/Roo-Code | repo 中繼資料 | Apache-2.0；已封存 |
| S60 | https://github.com/daaain/claude-code-log | 官方 README | JSONL → HTML／MD／JSON、TUI |
| S61 | https://github.com/simonw/claude-code-transcripts | 官方 README | 分頁 HTML |
| S62 | https://github.com/d-kimuson/claude-code-viewer | 官方 README | real-time conversation log viewing |
| S63 | https://github.com/disler/claude-code-hooks-multi-agent-observability | 官方 README | hook → Bun → SQLite → WebSocket → Vue |
| S64 | https://github.com/jhlee0409/omnilogue | 官方 README | 多 agent 本機歷史 |
| S65 | https://github.com/chiphuyen/sniffly | 官方 README | 統計、錯誤分類、分享 |
| S66 | https://github.com/ccusage/ccusage | repo 中繼資料 | 用量工具；MIT |
| S67 | https://github.com/withLinda/claude-JSONL-browser | repo 中繼資料 | JSONL → Markdown |
| S68 | https://docs.devin.ai/work-with-devin/devin-session-tools | 官方 | Progress 分頁、Shell 指令歷史 |
| S69 | https://swe-agent.com/latest/usage/inspector/ ；https://swe-agent.com/latest/usage/trajectories/ | 官方 | `.traj`；inspect／inspector |
| S69a | https://docs.openhands.dev/openhands/usage/cli/headless | 官方 | `--headless --json` 串流 JSONL |
| S69b | https://github.com/OpenHands/trajectory-visualizer | 官方 README | 時間軸、上傳軌跡、GitHub 驗證 |
| S70 | https://github.com/Cygnux-Labs/tracekit | 官方 README／repo 中繼資料 | 簽章者、雜湊鏈、簽章缺口、見證者、`.tkb` 離線查核；MIT；2026-09-26 建立 |
| S71 | https://github.com/quantumpipes/agent-capsule | 官方 README／repo 中繼資料 | capsule、SHA3-256＋Ed25519、hook 接法；Apache-2.0；2026-05-31 建立 |
| S72 | https://github.com/perathos-protocol/perathos | 官方 README／repo 中繼資料 | 只存雜湊、每回合簽 checkpoint、RFC 3161、MCP 代理；MIT；2026-05-14 建立 |
| S73 | https://github.com/somoore/agentprov | 官方 README／repo 中繼資料 | 雜湊鏈＋心跳；Apache-2.0；2026-06-17 建立 |
| S74 | https://github.com/cipherxsniper/agentproof | 官方 README／repo 中繼資料 | Ed25519＋SHA-256；不查核內容屬實；MIT；2026-08-14 建立 |
| S75 | https://github.com/in-toto/attestation | 官方 | attestation 框架 |
| S76 | https://github.com/in-toto/attestation/blob/main/spec/predicates/runtime-trace.md | 官方 | runtime-trace 用途為供應鏈步驟系統事件 |
| S77 | https://docs.sigstore.dev/logging/overview/ | 官方 | Rekor 透明日誌、append-only、inclusion proof |
| S78 | https://github.com/google/trillian | repo 中繼資料 | Apache-2.0 |
| S79 | https://github.com/sigstore/model-transparency | repo 中繼資料 | Apache-2.0 |
| S80 | https://artificialintelligenceact.eu/article/12/ | 官方（條文轉載站） | EU AI Act 第 12 條：高風險 AI 系統須能在生命週期內自動記錄事件（logs） |

合規面補充：EU AI Act 第 12 條要求高風險 AI 系統技術上能自動記錄事件【官方，S80】；Tracekit 與 perathos 的 README 把自己對照到 EU AI Act、SOC 2、ISO 42001 等【官方，S70、S72】。以 coding agent 為對象、由大型廠商推出的「AI 稽核軌跡」商業產品，本次查不到。

---

## 6. 不確定與沒查到的事

- **每一步的位元組數**：所有產品都查不到公開數字；只有計價單位（GB、事件、trace、units）。
- **OpenInference 規格**：規格頁兩個網址本次都取不到（一個無內容、一個 404），欄位與穩定度未查證。
- **OpenCode**：分享功能頁 404；子 session 在官方檢視介面中如何呈現，查不到。
- **Cline／Roo Code**：任務歷史的儲存位置與檢視方式，官方頁本次取不到；Roo Code repo 已封存，現況未查。
- **Cursor**：hooks 以外的本機轉錄檔格式、檢視介面查不到；授權查不到。
- **Devin**：本次只查到 Progress／Shell 歷史；「session replay」的官方說明查不到。
- **Datadog**：Claude Code 專頁 404；保留期、計價、子 agent 呈現細節未查。
- **Honeycomb、Weave、AgentOps、OpenLLMetry**：coding agent 專門整合、子 agent 呈現、保留期多數查不到。
- **Braintrust、LangSmith 平台本體授權**：只查到 SDK 授權。
- **Sigstore Rekor 授權**：未逐檔查（表中已標推論）。
- **Claude Code、Cursor 的授權**：本次未查。
- **竄改可察覺專案的成熟度**：Tracekit、agent-capsule、perathos、agentprov、agentproof 都只讀了 README 與 repo 中繼資料，沒有實際安裝驗證其宣稱；星數與建立日期是 2026-11-30 的快照。
- **社群工具**：只抽查了 8 個；Claude Code 生態裡的 viewer／dashboard 數量更多，未窮舉。
- **商業合規產品**：以 coding agent 為對象的 AI 稽核軌跡商業產品本次查不到，可能是搜尋範圍不足。
- 本文只讀文件，沒有安裝任何一個產品實測；表內「有」都是官方文件或 README 寫的，不是實測結果。
