# 唯讀分析 A：Vacant 病歷鏈 vs agent 原始轉錄體積

**這是描述性量測，不做統計檢定。** 本檔只含計數、位元組、比例與事件類型計數；不含題目、答案、實體名、檔案內容、私有目錄名或家目錄路徑。

## 抽樣規則（先寫死）

不是隨機抽樣：對交辦方指定的歸檔族做固定普查。候選必須有唯一 trace project 與 session JSONL（或 fallback 的 agent_stdout.log）。含 `step` 的鏈必須讓鏈上 session id 與 session 檔可辨識 id 相交，否則排除；零 `step` 鏈只能用目錄結構配對，分開報。任何路徑部分像複製批（`repairrepl*`、`realrev_repl*`）就不碰。

候選 2087 個；納入 636 個。排除計數：`{"missing_trace_projects": 1451}`。

Colab 的 `vacant do` 批次依交辦方抽查：`vacant-work/` 沒有保存病歷鏈，只有轉錄與 result.json；本次不拿那些批次硬湊鏈／轉錄對。

## 定義

- `chain_disk_bytes`：`chain.ndjson` 磁碟位元組＋封印卷磁碟位元組。封印卷若是 gzip，另記未壓縮位元組為 logical；本次資料如無封印卷，兩者相同。
- `chain_plus_objects_disk_bytes`：`chain_disk_bytes`＋同一 trace home 的 `objects/` 全部 blob 磁碟位元組。候選要求一個 trace home 只有一個 project，所以 blob 可歸給同一嘗試。
- 步：主分析用鏈上 `step` 事件數；分組與成長擬合的 x 軸用轉錄中的 assistant tool-call 數。兩者很接近但不必完全相同（差異表在 JSON）。
- 比：`chain_disk_bytes / transcript_bytes`；含 blob 版為 `chain_plus_objects_disk_bytes / transcript_bytes`。
- 百分位用線性內插；線性擬合是單變數最小平方，R² 只作描述。

## 來源類別分布

| 類別 | step-chain n | zero-step-chain n |
|---|---:|---:|
| exam_draft_c0 | 150 | 0 |
| exam_feedback_c0 | 60 | 0 |
| rfh4_H | 27 | 0 |
| rfh4_smoke_H | 2 | 0 |
| rounds_main_c0 | 36 | 0 |
| rounds_small_c0 | 25 | 0 |
| web_formal_repair_c0 | 0 | 156 |
| web_multi_c0 | 0 | 156 |
| web_repair_pilot_c0 | 24 | 0 |

## 主分析組（有 step 的鏈）整體

- n = 324；chain step 總數 = 6628；轉錄 tool-call 總數 = 6868。
- 鏈／轉錄（不含 blob）：median [q1,q3] = 0.1200 [0.0759, 0.2961]。
- 鏈＋blob／轉錄：median [q1,q3] = 1.1811 [0.7222, 1.7153]。
- 每 step 鏈位元組（不含 blob）：median [q1,q3] = 1848.1 [1625.3, 1984.7] bytes/step。
- 每 step 鏈＋blob 位元組：median [q1,q3] = 15677.4 [4474.5, 32657.9] bytes/step。
- 轉錄每 tool-call 位元組：median [q1,q3] = 14094.3 [5079.4, 24289.2] bytes/call。
- chain `step` 數與轉錄 tool-call 數完全相同的嘗試：286/324。

## 依轉錄 tool-call 數分組（主分析組）

| 步數 | n | 鏈 bytes median [q1,q3] | 鏈+blob bytes median [q1,q3] | 轉錄 bytes median [q1,q3] | 鏈/轉錄 median [q1,q3] |
|---|---:|---:|---:|---:|---:|
| 1-10 | 110 | 14868 [12230, 17347] | 229115 [57248, 443814] | 187899 [50736, 263167] | 0.0890 [0.0506, 0.2388] |
| 11-30 | 176 | 27794 [22766, 33551] | 240854 [63328, 446085] | 202848 [54059, 325207] | 0.1301 [0.0974, 0.4181] |
| 31-100 | 25 | 61199 [47807, 77137] | 286376 [229316, 400764] | 373918 [300407, 498299] | 0.1623 [0.1024, 0.2296] |
| >100 | 13 | 163624 [115798, 195411] | 315844 [251785, 481338] | 643649 [462095, 745967] | 0.1972 [0.1731, 0.3044] |

### 對步數的描述性線性擬合（主分析組）

| y | slope bytes/call | intercept bytes | R² | n |
|---|---:|---:|---:|---:|
| chain | 1104.7 | 8784.2 | 0.9278 | 324 |
| chain+blob | 77.3 | 359950.2 | 0.0000 | 324 |
| transcript | 2947.7 | 189228.9 | 0.2281 | 324 |

## 零 step 鏈對照

- n = 312。這批鏈沒有任何 `step` 事件，事件總量主要來自其他類型；它們不能用來估每步病歷成本。
- 鏈／轉錄（不含 blob）：median [q1,q3] = 0.0570 [0.0303, 0.1167]；鏈＋blob／轉錄：1.0228 [0.7081, 1.6349]。
- 事件類型總計：`{"source_fetch": 12036, "trace_genesis": 312, "unrecorded_change": 260}`。

## 最長的 5 個嘗試（依轉錄 tool-call 數）

完整欄位在 `record_size.json` 的 `longest5_by_transcript_tool_calls`；此處列核心數字。

| rank | 類別 | cohort | transcript calls | chain steps | chain bytes | sealed bytes | objects bytes/count | chain+blob bytes | transcript bytes | 鏈/轉錄 | 鏈+blob/轉錄 | chain bytes/step | chain+blob bytes/step |
|---:|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 1 | rfh4_H | step_chain | 313 | 312 | 335152 | 0 | 84423/171 | 419575 | 608707 | 0.5506 | 0.6893 | 1074.2 | 1344.8 |
| 2 | rfh4_H | step_chain | 218 | 214 | 235345 | 0 | 80499/126 | 315844 | 726024 | 0.3242 | 0.4350 | 1099.7 | 1475.9 |
| 3 | web_multi_c0 | zero_step_chain | 206 | 0 | 133063 | 0 | 222976/9 | 356039 | 287297 | 0.4632 | 1.2393 | — | — |
| 4 | web_multi_c0 | zero_step_chain | 200 | 0 | 18913 | 0 | 177454/5 | 196367 | 510369 | 0.0371 | 0.3848 | — | — |
| 5 | exam_draft_c0 | step_chain | 188 | 188 | 322860 | 0 | 523061/261 | 845921 | 445239 | 0.7251 | 1.8999 | 1717.3 | 4499.6 |

### 最長 5 個的完整計數

#### 1. rfh4_H（step_chain；a0630）

- chain：`chain.ndjson` 335152 bytes；封印卷 0 卷／0 檔，磁碟 0 bytes，未壓縮 0 bytes；chain 磁碟合計 335152 bytes，logical 合計 335152 bytes。
- chain 事件：316 筆（非空行 316、malformed 0）；類型分布 `{"prompt": 1, "session_closed": 1, "session_seen": 1, "step": 312, "trace_genesis": 1}`。
- objects：171 個、84423 bytes；三者合計（chain＋sealed＋objects）419575 bytes（logical 419575 bytes）。
- transcript：session_jsonl，1 檔、608707 bytes、631 行、malformed 0 行、tool calls 313。
- 步數與每步：chain steps 312；chain/step 1074.21 bytes；chain+blob/step 1344.79 bytes；transcript/tool-call 1944.75 bytes。
- 比：chain/transcript 0.550597；chain+blob/transcript 0.689289；logical 版分別為 0.550597、0.689289。

#### 2. rfh4_H（step_chain；a0622）

- chain：`chain.ndjson` 235345 bytes；封印卷 0 卷／0 檔，磁碟 0 bytes，未壓縮 0 bytes；chain 磁碟合計 235345 bytes，logical 合計 235345 bytes。
- chain 事件：218 筆（非空行 218、malformed 0）；類型分布 `{"prompt": 1, "session_closed": 1, "session_seen": 1, "step": 214, "trace_genesis": 1}`。
- objects：126 個、80499 bytes；三者合計（chain＋sealed＋objects）315844 bytes（logical 315844 bytes）。
- transcript：session_jsonl，1 檔、726024 bytes、441 行、malformed 0 行、tool calls 218。
- 步數與每步：chain steps 214；chain/step 1099.74 bytes；chain+blob/step 1475.91 bytes；transcript/tool-call 3330.39 bytes。
- 比：chain/transcript 0.324156；chain+blob/transcript 0.435032；logical 版分別為 0.324156、0.435032。

#### 3. web_multi_c0（zero_step_chain；a0144）

- chain：`chain.ndjson` 133063 bytes；封印卷 0 卷／0 檔，磁碟 0 bytes，未壓縮 0 bytes；chain 磁碟合計 133063 bytes，logical 合計 133063 bytes。
- chain 事件：207 筆（非空行 207、malformed 0）；類型分布 `{"source_fetch": 205, "trace_genesis": 1, "unrecorded_change": 1}`。
- objects：9 個、222976 bytes；三者合計（chain＋sealed＋objects）356039 bytes（logical 356039 bytes）。
- transcript：session_jsonl，1 檔、287297 bytes、417 行、malformed 0 行、tool calls 206。
- 步數與每步：chain steps 0；chain/step — bytes；chain+blob/step — bytes；transcript/tool-call 1394.65 bytes。
- 比：chain/transcript 0.463155；chain+blob/transcript 1.239272；logical 版分別為 0.463155、1.239272。

#### 4. web_multi_c0（zero_step_chain；a0156）

- chain：`chain.ndjson` 18913 bytes；封印卷 0 卷／0 檔，磁碟 0 bytes，未壓縮 0 bytes；chain 磁碟合計 18913 bytes，logical 合計 18913 bytes。
- chain 事件：30 筆（非空行 30、malformed 0）；類型分布 `{"source_fetch": 29, "trace_genesis": 1}`。
- objects：5 個、177454 bytes；三者合計（chain＋sealed＋objects）196367 bytes（logical 196367 bytes）。
- transcript：session_jsonl，1 檔、510369 bytes、405 行、malformed 0 行、tool calls 200。
- 步數與每步：chain steps 0；chain/step — bytes；chain+blob/step — bytes；transcript/tool-call 2551.84 bytes。
- 比：chain/transcript 0.037058；chain+blob/transcript 0.384755；logical 版分別為 0.037058、0.384755。

#### 5. exam_draft_c0（step_chain；a0275）

- chain：`chain.ndjson` 322860 bytes；封印卷 0 卷／0 檔，磁碟 0 bytes，未壓縮 0 bytes；chain 磁碟合計 322860 bytes，logical 合計 322860 bytes。
- chain 事件：384 筆（非空行 384、malformed 0）；類型分布 `{"prompt": 1, "session_seen": 1, "source_fetch": 193, "step": 188, "trace_genesis": 1}`。
- objects：261 個、523061 bytes；三者合計（chain＋sealed＋objects）845921 bytes（logical 845921 bytes）。
- transcript：session_jsonl，1 檔、445239 bytes、383 行、malformed 0 行、tool calls 188。
- 步數與每步：chain steps 188；chain/step 1717.34 bytes；chain+blob/step 4499.58 bytes；transcript/tool-call 2368.29 bytes。
- 比：chain/transcript 0.725139；chain+blob/transcript 1.899926；logical 版分別為 0.725139、1.899926。

## 誠實邊界

- 這是磁碟體積對照，不是網路傳輸量、token 數或記憶體成本。
- `objects/` 含輸入、輸出與工作區版本等 blob；把它除以 step 是總存量／步數，不是每步邊際寫入量。
- 零 step 鏈的存在本身只表示這些歸檔的鏈事件類型如此；本分析不推斷原因。
- 線性擬合未調整批次、題型或 agent 差異，也不做檢定。
