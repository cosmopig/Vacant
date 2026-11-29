# 冒煙 c0 初稿 Token 兩台差 6.3 倍原因稽核（1003 vs 1004）

- **結論摘要**：1003（`set_A01`）`860,571` vs 1004（`set_A03`）`136,489`（**6.31×**）**並非主機設定或模型上下文長度不一致所致**，而是兩台冒煙分配到不同題組，`set_A01` 有兩頁 HTML 超過 pi `bash` 工具 **50 KiB（51,200 B）去頭留尾截斷上限**，裁掉頁首表格卻把頁尾 HTML 塞進上下文，引發 17 次 `curl|grep` 重抓與高上下文試錯，再觸發 49.2K 自動壓縮逐出早輪、迫使重讀，形成 `3.00× 輪數 × 2.13× 單輪平均 input ≈ 6.31×` 的放大。數字詳見 [smoke_token_asymmetry.json](smoke_token_asymmetry.json)。

## 1. 對話輪數、工具呼叫、每輪 Token 與計數口徑

| 指標（c0） | 1003（`set_A01`） | 1004（`set_A03`） | 1003 / 1004 | 證據檔與欄位 |
|---|---:|---:|---:|---|
| 總計 / input / output token | 860,571 / 857,456 / 3,115 | 136,489 / 134,218 / 2,271 | 6.31× / 6.39× / 1.37× | `c0/run/run.json:usage`、`A/cell.json:used_tokens_total` |
| 模型呼叫輪數（`calls`） / 耗時 | 27 輪 / 73.959s | 9 輪 / 37.089s | 3.00× / 1.99× | `c0/done.json:usage.calls,wall_s` |
| 單輪 input（T01 / 中位 / 平均 / 峰值） | 1,638 / 31,186 / 31,758 / 49,131 | 1,638 / 2,683 / 14,913 / 42,947 | 1.00× / 11.6× / 2.13× / 1.14× | `c0/run/sessions/*.jsonl:message.usage.input` |
| 工具呼叫總數（種類；`isError` 數） | 26（`bash` 22、`read` 2、`edit` 1、`write` 1；錯 10） | 8（`bash` 5、`read` 2、`edit` 1；錯 1） | 3.25× | `sessions/*.jsonl:toolCall`、`toolResult.isError` |
| 內部對照：F 臂 `round_1` token（輪） | 25,537（3 輪，18.263s） | 23,514（3 輪，12.714s） | 1.09× | `F/round_1/run/run.json:usage` |

- **Token 計在哪**：`ops/redo/redo.py:usage_from_log` 解析 `c0/run/agent.log`（pi `--mode json` 事件流），僅累加 `type=="message_end"` 且 `message.role=="assistant"`（排除 `stopReason=="error"`／`errorMessage`）的 `message.usage.{input,output}`，寫入 `c0/run/run.json:usage` 與 `c0/done.json:usage`，再由 `ops/d2/expT_feedback.py:usage_total_tokens` 計入 `<arm>/cell.json:used_tokens_total`。兩台 `cacheRead=cacheWrite=0`，且 `sessions/*.jsonl` 與 `agent.log`、`run.json`、`cell.json` 逐筆吻合。
- **未計入的壓縮摘要呼叫**：1003 在 `c0/run/agent.log` 的 `type=="compaction_end"` 另記有摘要呼叫 `result.usage`（`input=1,711`, `output=356`, `totalTokens=2,067`，佔 0.24%），未被 `usage_from_log` 計入 `run.json`（1004 為 0）。
- **階段拆解（1003）**：T01–T04 初始＋首次截斷僅耗 `8,531`（1.0%）；T05–T10 試錯＋第二次截斷耗 `173,105`（20.1%）；T11–T16 連 6 輪在 `48.5K–49.1K` 反覆 grep `page_2` 耗 `293,286`（34.1%）；T17–T27 壓縮後重讀與補查耗 `385,649`（44.8%）。

## 2. 頁面讀取（靜態頁大小、重抓次數、回傳大小與截斷）

- **靜態頁大小（`c0/site_frozen/`，匿名記為 `index`、`page_1..3`）**：
  - 1003（`set_A01`）合計 `266,183 B`：`index` `317 B`、`page_1` `41,755 B`、**`page_2` `161,086 B`**、**`page_3` `63,025 B`**（**2 頁 > 51,200 B**）。
  - 1004（`set_A03`）合計 `111,705 B`：`index` `341 B`、`page_1` `40,376 B`、`page_2` `42,603 B`、`page_3` `28,385 B`（**0 頁 > 51,200 B**）。
- **抓取次數與重抓（`access.jsonl` `arm=="c0"` 與 `c0/snapshot/vh/.../egress.jsonl` 來源請求完全一致）**：
  - 1003 共 **23 次 HTTP GET**（`index=1`、`page_1=2`、`page_2=17`、`page_3=3`，對應 22 次 `bash` 呼叫——T08 的 `grep || curl` 單輪觸發 2 次 GET）；伺服器實際傳輸 `3,011,364 B`（27.0×），工具回傳 HTTP 文字合計 `164,137 B`（單次最高 `51,250 B`；其中 9 次 `curl|grep` 無匹配退出碼 1，僅回傳 `39 B`）。
  - 1004 共 **4 次 HTTP GET**（每頁恰 1 次、無重抓、0 次錯誤），傳輸與工具回傳皆為 `111,705 B`（單次最高 `42,603 B`）。
- **50 KiB 去頭留尾截斷（`sessions/*.jsonl` `toolResult.details.truncation`）**：1003 在 T04（`page_3`：留末 `487/540` 行、`51,083/63,025 B`）與 T08（`page_2`：留末 `168/863` 行、`51,048/161,086 B`）觸發 `truncatedBy="bytes"`（`maxBytes=51200`）。因 pi `bash` 裁掉檔頭、只留檔尾，頁首資訊表消失，但 ~39K token 的頁尾 HTML 留在上下文中；1004 觸發截斷 **0 次**。

## 3. 上下文壓縮、截斷與 `stopReason`

- **`stopReason` 與超限檢查**：兩台在 `agent.log`（`message_end`）與 `sessions/*.jsonl` 皆為 **0 次 `"length"`、0 次 `"error"`、0 次 `"Context size has been exceeded"`**（1003：`toolUse=26, stop=1`；1004：`toolUse=8, stop=1`）。
- **自動壓縮（1003 = 1 次，1004 = 0 次）**：1003 在 T16（`input=49,131`）後觸發 pi 門檻壓縮（`sessions/*.jsonl:type=="compaction"`、`agent.log:compaction_start/end`：`reason="threshold"`, `fromHook=false`, `aborted=false`, `willRetry=false`, `tokensBefore=49,215` ≈ `65,536 - 16,384` reserve, `estimatedTokensAfter=20,185`, `summary_chars=1,484`）。保留起點 `firstKeptEntryId` 落在 T05，**逐出 T01–T04（`report.md` 與 `page_3`）**，卻保留 T08 截斷後的 51 KB `page_2` 尾段與 T10 的 20 KB `page_1`，因此 T17 input 仍高掛 `29,143`，且後續被迫重讀 `report.md`（T21）並重抓 `page_3` 兩次（T22–T23），將上下文再度推回 `45,239`。

## 4. pi 設定一致性比對（root 紀錄 vs `repairpilot/models.json`）

- 兩台 smoke root 內無 `models.json` 副本（`ops/d2/run_expT.py:_setup_live_fresh` 複製到臨時 `live/cfg` 作為 `PI_CODING_AGENT_DIR`；`c0/snapshot/` 僅存 `ws` 與 `vh`），但兩份 `RUN.json` 除 `started` 外**逐欄一致**（同 `plan_sha256`、`runner_sha256`、`script_sha256`），且 `plan_body.agentcfg.models_json_sha256`（`12aa6207...`）與現行 `repairpilot/models.json` SHA-256 完全相符。
- 逐欄比對 `repairpilot/models.json`（`lms1003q9` vs `lms1004q9`）、`RUN.json:plan_body.providers` 與 `sessions/*.jsonl`（`model_change`、`thinking_level_change`、assistant `api`/`model`）：`id="qwen/qwen3.5-9b"`、`name="qwen3.5-9b-nothink"`、`contextWindow=65536`、`maxTokens=8192`、`samplingParams={"reasoning_effort":"none"}`、`api="openai-completions"`、`compat={supportsDeveloperRole:false, supportsReasoningEffort:false}`、`thinkingLevel="off"` **全數一致**（僅端點主機不同）。兩台 T01 input 同為 `1,638` 驗證起始輸入編碼一致。

## 5. 伺服器端唯讀 `GET /api/v0/models` 比對

- 實時唯讀 `GET /api/v0/models` 回傳 HTTP 200：1003（`total_listed=1, loaded=1`）與 1004（`total_listed=7, loaded=1`）已載入之 `qwen/qwen3.5-9b` **11/11 欄位兩台完全相同，且與 `host_alignment.json` 完全吻合**：`state="loaded"`、`loaded_context_length=65536`（= pi `contextWindow`）、`max_context_length=262144`、`quantization="Q4_K_M"`、`arch="qwen35"`、`compatibility_type="gguf"`、`type="vlm"`、`capabilities=["tool_use"]`。既知差異僅限 `host_alignment.json` 已登記之 4 項 LM Studio v1 建置預設欄位（`context_checkpoints`、`reasoning_budget_message` 及停用之 `speculative_draft_*`）。

## 6. 結論與對正式 Pilot 之影響

1. **差異根因**：主因是**題組頁面大小跨越 pi `bash` 50 KiB 去頭留尾截斷門檻**（`set_A01` 兩頁超限 vs `set_A03` 零頁超限），誘發多輪高上下文 `curl|grep` 重抓與 49.2K 門檻壓縮重來；早先 `smoke_1003_pre_hookmeta` 同跑 `set_A01` 亦出現 `1,010,151` token（35 輪、2 次壓縮），而直接給摘要片段、不抓 raw HTML 的 F 臂 `round_1` 兩台僅差 1.09×，排除主機或設定漂移為主因。
2. **對正式 Pilot 影響與分層**：每個 `(set, rep)` 的配對臂綁定單一主機且 `A/S/L/R` 共用 c0，**格內臂比較不受主機不對稱干擾**；但分析上**必須維持決策方要求之按主機（1003／1004）分層描述統計**，並建議同步按「**題組是否含 >50 KiB 頁 / 是否觸發 compaction**」分層加註——因為：(a) 單一超限題組在 c0 即可消耗 1.5M 預算逾半（本例 57.4%），在 12 題組 pilot 內會主導右偏方差與正式批 `B_cap` 校準；(b) `n=1` 題組尚不足以完全排除 4 項 LM Studio v1 建置差異的次要影響；(c) 若正式批發生多次壓縮，應附註 `usage_from_log` 未計入之每次約 2.1K 摘要 token。
