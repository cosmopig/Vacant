# 唯讀分析 A：Vacant 病歷鏈 vs agent 原始轉錄體積

**這是描述性量測，不做統計檢定。** 本檔只含計數、位元組、比例與事件類型計數；不含題目、答案、實體名、檔案內容、私有目錄名或家目錄路徑。

## 抽樣規則（先寫死）

不是隨機抽樣：對交辦方指定的歸檔族做固定普查。候選必須有唯一 trace project 與 session JSONL（或 fallback 的 agent_stdout.log）。含 `step` 的鏈必須讓鏈上 session id 與 session 檔可辨識 id 相交，否則排除；零 `step` 鏈只能用目錄結構配對，分開報。任何路徑部分像複製批（`repairrepl*`、`realrev_repl*`）就不碰。

候選 2087 個；納入 636 個。排除計數：`{"missing_trace_projects": 1451}`。

Colab 的 `vacant do` 批次依交辦方抽查：歸檔的 `vacant-work/` 沒有 `trace/projects/*/chain.ndjson`，只有轉錄與 result.json；本次不拿那些批次硬湊鏈／轉錄對。原因見文末專節。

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

## 依來源分開（主分析組＝有 step 的鏈）

`rfh4_H` 這組含 `rfh4_smoke_H`；另一組把其餘已量到的私有歸檔類別合併。每步、步數分組與線性擬合仍只用 session id 對得上且有 `step` 的鏈；零 `step` 鏈不混入那些分母，只另列「全部有鏈」比例作對照。各組筆數照實列，不拿沒有鏈的批次湊數。

| 組 | step-chain n | zero-step n | step 鏈/轉錄 | step 鏈+blob/轉錄 | 全部有鏈 鏈/轉錄 | 全部有鏈 鏈+blob/轉錄 | chain bytes/step | chain+blob bytes/step |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| rfh4_H（含 rfh4_smoke_H） | 29 | 0 | 0.1802 [0.1343, 0.2626] | 0.4456 [0.3309, 0.8123] | 0.1802 [0.1343, 0.2626] | 0.4456 [0.3309, 0.8123] | 1261.2 [1156.6, 1381.9] | 3601.4 [2276.2, 4631.8] |
| 私有區網頁類批次（非 rfh4 各類別合併） | 295 | 312 | 0.1160 [0.0748, 0.3071] | 1.2923 [0.7931, 1.8302] | 0.0903 [0.0437, 0.1623] | 1.1531 [0.7462, 1.6932] | 1864.2 [1737.1, 1993.7] | 18104.2 [5774.5, 35901.2] |

### rfh4_H（含 rfh4_smoke_H）

類別 n：step-chain＝rfh4_H 27、rfh4_smoke_H 2；zero-step-chain＝無。

| 步數 | n | 鏈 bytes median [q1,q3] | 鏈+blob bytes median [q1,q3] | 轉錄 bytes median [q1,q3] | 鏈/轉錄 median [q1,q3] |
|---|---:|---:|---:|---:|---:|
| 1-10 | 6 | 10488 [10409, 11260] | 32469 [23750, 35936] | 43191 [38903, 46682] | 0.2535 [0.2429, 0.2747] |
| 11-30 | 10 | 18448 [16719, 24724] | 54948 [46769, 75592] | 102821 [63614, 144882] | 0.1975 [0.1433, 0.2625] |
| 31-100 | 5 | 36024 [28209, 41620] | 147953 [141260, 154057] | 394758 [354780, 447175] | 0.1054 [0.0795, 0.1085] |
| >100 | 8 | 119872 [96571, 186393] | 271602 [150624, 313358] | 721095 [572054, 780285] | 0.1794 [0.1579, 0.2270] |

| y | slope bytes/call | intercept bytes | R² | n |
|---|---:|---:|---:|---:|
| chain | 1033.9 | -1813.8 | 0.9729 | 29 |
| chain+blob | 1283.6 | 51180.8 | 0.7626 | 29 |
| transcript | 3147.6 | 120536.1 | 0.6058 | 29 |

### 私有區網頁類批次（非 rfh4 各類別合併）

類別 n：step-chain＝exam_draft_c0 150、exam_feedback_c0 60、rounds_main_c0 36、rounds_small_c0 25、web_repair_pilot_c0 24；zero-step-chain＝web_formal_repair_c0 156、web_multi_c0 156。

| 步數 | n | 鏈 bytes median [q1,q3] | 鏈+blob bytes median [q1,q3] | 轉錄 bytes median [q1,q3] | 鏈/轉錄 median [q1,q3] |
|---|---:|---:|---:|---:|---:|
| 1-10 | 104 | 15018 [12834, 17506] | 236367 [131896, 449430] | 193239 [109414, 273466] | 0.0880 [0.0475, 0.1236] |
| 11-30 | 166 | 27958 [22992, 33630] | 245888 [74458, 463814] | 209118 [51129, 337311] | 0.1290 [0.0954, 0.4356] |
| 31-100 | 20 | 65595 [51833, 85381] | 329247 [272719, 463417] | 373918 [298936, 584991] | 0.1735 [0.1082, 0.2308] |
| >100 | 5 | 195411 [163624, 195411] | 482366 [481338, 644424] | 643649 [445239, 643649] | 0.3036 [0.3036, 0.3044] |

| y | slope bytes/call | intercept bytes | R² | n |
|---|---:|---:|---:|---:|
| chain | 1325.5 | 6386.9 | 0.9486 | 295 |
| chain+blob | 929.5 | 368397.2 | 0.0025 | 295 |
| transcript | 3254.3 | 189466.3 | 0.1393 | 295 |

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

## `vacant do`（重開模式）歸檔批次沒有病歷鏈的原因

**結論：若問題是『為什麼歸檔裡完全看不到 `trace/projects/*/chain.ndjson`』，答案是 (c)：有寫鏈，但寫在沒被歸檔的 `$VACANT_HOME`。不是 (b)。** 重開模式會把本次執行的 `restart_receipt` append 到專案鏈；歸檔 metadata 裡 e4b_hardpy26 的 P 臂 130/130、confirm3 的 P 臂 170/170、smoke_confirm3 的 P 臂 2/2 都是 `receipt.recorded=true`，且記下的 chain path 形狀是 `$HOME/.vacant/trace/projects/<project_key>/chain.ndjson`（receipt seq 皆為 2）。這是歸檔內 `result.json` 欄位的直接證據；chain 檔本體沒有被帶回，所以無法再直接讀它。

**但若問題是『為什麼沒有逐步 `step` 病歷』，答案是 (a)：每步掛鉤沒有開。** 無契約的 `vacant do` 走重開模式，`--hooks` 預設關；兩份計畫的 P 臂 argv 都沒有 `--hooks`，config 也只複製 models.json、不載入 Vacant 的 pi 擴充。即使當時把 `$VACANT_HOME` 收進來，能期待的通常也只是 genesis＋`restart_receipt`，不是逐步病歷。

程式與歸檔對照（批次用的是 rc5-final＝`1d764cc69` 的 0.9.2 wheel）：

- `vacant_network/adapters/cli.py:47-50`：找不到契約就走 `_do_restart`；所以 `vacant_network/adapters/run.py` 那條有契約路徑（同版本 `:470-489` 的 `_trace_start`）不是這批執行的路徑。
- `vacant_network/adapters/cli.py:119-164、357-358`：重開模式說明每步掛鉤預設不掛，`hooks=bool(args.hooks)`；`vacant_network/adapters/agents.py:447-464` 顯示 pi 的 Vacant extension 只在 hooks 為真時加進 argv。
- `vacant_network/adapters/restart.py:7311-7322`：重開模式的工作目錄放在 `work_root()`；`:6721-6820` 的 `_record_receipt` 用 `Recorder` append `restart_receipt`。
- `vacant_network/trace/recorder.py:116-117、288-293`：trace home 是 `state_dir()/trace`，chain 在 `projects/<project_key>/chain.ndjson`；`vacant_network/intake/statepaths.py:12-22`：`VACANT_HOME` 未設時是 `$HOME/.vacant`，而 `VACANT_WORK` 只改工作目錄，不改 trace home。
- 計畫的 P 臂只設 `VACANT_WORK={logs}/vacant-work`，沒有設 `VACANT_HOME`。harness（`e1bffb91cee3:ops/redo/redo.py:616-686`）把 `{logs}` 指到 cell 內、只歸檔 cell workspace 與本來就在 cell 內的 logs；Colab 收尾（`e1bffb91cee3:ops/redo/colab/vm_run_batch.sh:187-193`）只 `tar -C $RUN_ROOT`。因此漏掉的是 VM 上 run root 外的 `$HOME/.vacant/trace/`。

證據性質：**混合**。『receipt 曾成功 append、chain path 的形狀』有歸檔 metadata 的直接欄位證據；『實體鏈檔為何不在 tarball』是讀程式＋讀歸檔 metadata 的推定（tar 範圍與環境變數都可直接對照，但 VM 上的鏈檔本體已不可讀）。

## 誠實邊界

- 這是磁碟體積對照，不是網路傳輸量、token 數或記憶體成本。
- `objects/` 含輸入、輸出與工作區版本等 blob；把它除以 step 是總存量／步數，不是每步邊際寫入量。
- 零 step 鏈的存在本身只表示這些歸檔的鏈事件類型如此；本分析不推斷原因。
- 線性擬合未調整批次、題型或 agent 差異，也不做檢定。
