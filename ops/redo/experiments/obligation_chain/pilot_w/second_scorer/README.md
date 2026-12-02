# pilot W 第二判分實作（score2，修訂 4）

PREREG_PILOT_W_DRAFT.md §6 要的「第二判分實作」：從 `calls.jsonl` 的**原始回應**、`arm_calls.jsonl` 的每通紀錄
（要求核銷的項目、可引用的抓取事件）與題目資料，獨立重做回覆解析、證據行檢查、名次重算、結果歸類與逐份判斷；
開結果時用 `compare.py` 與主實作的 `cases_out.jsonl` 逐案比對，不一致的案不計分。只用標準函式庫，
**不 import `pilot_w` 的任何程式**，也沒讀它們（見最後的獨立性聲明）。

**規格＝`../SPEC_CHANGES_REV4.md`**（U1–U17，U1＝S0；後半「修訂 4 第二批」：V1–V8 定案、A 四臂同一種項目列法、
B 主批三個取樣種子與三種子合計的判勝五條、C 成本表）。先前列的 U1–U17、V1–V8 都已由那份文字定案；
這裡只列**第二批之後仍不明之處**（W1–）。

**沒有跑過任何真模型。** 測試全部用 `synth.py` 合成的假模型紀錄。

## 檔案

| 檔 | 是什麼 |
|---|---|
| `score2.py` | 判分本體（主批四臂、能力門檻批）；`--cases-out` 寫出 SPEC 格式的逐案輸出 |
| `compare.py` | 主實作 `cases_out.jsonl` vs score2：逐案比對（U14）、欄位差異、彙總表比對、寫出不一致案清單 |
| `synth.py` | 測試用：照 SPEC 產生 `calls.jsonl`（含 `prompt`）與 `arm_calls.jsonl`（`asked`、`valid_events`）與假模型回覆：oracle、never_changes、cue_means_change、always_affects、flip_on_return、random_pointer、broken、fenced、think、wrong_line、line_as_text、wrong_event、stale_event、cannot_tell、cannot_tell_then_oracle、w4_hard_affects；門檻批 oracle／fenced／always_*／broken／bad_enum |
| `tests/test_pilot_w_second_scorer.py` | 71 個測試（含參數化），約 15 秒 |

## 用法（從 `pilot_w/second_scorer/`）

```
python score2.py --batch-dir RUN_S1 --batch-dir RUN_S2 --batch-dir RUN_S3 --out score2.json --cases-out co.jsonl
        # 每個目錄一個取樣種子（calls.jsonl＋arm_calls.jsonl＋run_manifest.json）；W2：種子＝manifest 的 sampling.seed，
        # 任一通 request.seed 不符就報錯、不計分
python score2.py --calls GATE_DIR/calls.jsonl --out score2_gate.json                  # 門檻批（一個種子；X2：同目錄要有 run_manifest.json）
python compare.py --main-cases RUN_S1/cases_out.jsonl@20261201 --main-cases RUN_S2/cases_out.jsonl@20261202 \
                  --main-cases RUN_S3/cases_out.jsonl@20261203 --mine score2.json --out cmp.json --exclude-out excl.json
python score2.py --batch-dir ... --exclude excl.json --out score2_agreed.json      # U14：排除（種子, 案）
python compare.py --main-score RUN_S1/score.json --seed 20261201 --mine score2.json --out agg.json   # 單一種子的彙總表
python -m pytest -q tests/
```

## 輸入

- `calls.jsonl`（`pw_run_model.py` 寫）：`arm`、`case_id`、`handoff`、`call`、`call_index`、`status`、`text`、`prompt`、`prompt_sha256`。
  score2 核對 `sha256(prompt) == prompt_sha256`。
- `arm_calls.jsonl`（U3）：與主批每一通一一對應、順序相同：`arm`、`case_id`、`handoff`、`call`、`prompt_sha256`、`asked`、`valid_events`。
  score2 用 `asked` 決定這一通讀哪些項目、用 `valid_events` 核對 `log_event_id`；另依規格自己推一次「該問什麼、該看得到哪些文件」，
  不同就在該案 `notes` 標出（`asked_differs_from_spec`、`valid_events_docs_differ`、`arm_calls_misaligned`、`arm_calls_sha_mismatch`）。

## 輸出

主批 `score2.json`（`score_batches`）：`seeds`；`combined`（三種子合計的六類計數、W2＋W3 正確數與逐種子值、
各臂三種子間的極差、各臂三種子間的逐案一致率〔三種子全同的比例與兩兩比例〕）；`primary`（判勝五條 `criteria`、`direction`、
合計差、逐種子差、20 群的群內差）；`sensitivity_strict_parse` 與 `sensitivity_infra_void`（排除的（種子, 案）與重算結果）；
`reconstructed_units`；`cost`（逐種子與合計：呼叫數、輸入／輸出 token、缺 token 的通數、牆鐘、退回次數、每案平均）；
`per_seed`（每個種子的單批表，含 U13 配對檢定）；`cases`（所有種子的逐案列）。單一種子的單批表欄位如下——
`cases`（每臂每案：SPEC 逐案欄位 `arm, case_id, variant, status, value, outcome, returned, undischarged, rulings`，
另有 `ruling_detail`、`affecting_rulings`、`recompute_notes`、`parse`、`notes`、`check_log`）；`counts`；`w2_plus_w3_correct`；`ruling`；
`paired`（每組：`by_base_W2+W3` 20 單位、`by_case_W2+W3` 40 單位、群內差）；`primary`（§5 四條判準、`direction`、兩種 McNemar）；
`sensitivity_infra_void`；`sensitivity_strict_parse`（U2：排除案後重算）；`parse_status_counts`；`batch_notes`；`incomplete`。
門檻批：三個指標、cannot_tell、unparseable、questions_all_rulings_right、eligible、`sensitivity_strict_parse`（嚴格解析直接重算）。

## 判分規則與依據（全部對應 SPEC_CHANGES_REV4.md）

| 規則 | SPEC |
|---|---|
| 解析：刪 `<think>…</think>`（不分大小寫、跨行、最短配對）→ 去空白 → 剝一層 ```` ``` ````／```` ```json ```` → 整段必須是有 `evidence` 物件的 JSON 物件；空字串、infra_void＝無法解析 | U2 |
| 嚴格敏感度：主批找出「嚴格不可解析、寬鬆可解析」的呼叫，其案在所有臂排除後重算；門檻批直接嚴格重算 | U2（ea8f3e34b） |
| 指標：四個鍵必須有（多的忽略）；`(log_event_id, doc_id)` 在該通 `valid_events`；sha 等於該文件；`line_no` 是整數且在 1..行數；標頭行不收 | U3、U17、LABELLING |
| P-IDENTITY-BIB 只收同場比賽 start list 的 `bib B \| 姓名 \| 車隊`（bib、姓名都對） | U4、L-ID-1..8 |
| P-STATUS／P-AGGREGATE：這一通看得到的最新 index 的 bib 行／stage 行；stage 行列出的每份都要看得到 | prompts、L-ST、L-AG |
| W-RULING@D：D（或推翻它、列在最新 index 的上訴 communique）的 `Decision:` 行；relevance 必須是前兩種，`cannot_tell`／缺 → 不核銷、走退回 | prompts、L-RU、U5、U15 |
| 只讀 `asked` 裡的項目 | U8 |
| 項目：三條固定＋看得到的、晚於草稿來源的該賽段 communique＋最新 index 列出而沒提供的＋列出且晚於來源的 | U9、policy |
| arm3 重開：已核銷項目的依賴（P-ID＝所引文件；P-ST／P-AG＝所引文件、當時最新 index、它列出且已抓到的裁決；W-RULING＝所引文件、當時最新 index）出現不同版本就重開；index 版本＝第 5 行起的內容 | U7 |
| 退回：最後一次交接後有未核銷項目才一次 | U10 |
| 釋出：最後一次交接（含退回）後全部核銷 → certified（值＝重算），否則 provisional（值＝草稿） | U11、U12 |
| 重算：別人的裁決 −1（classified 時、無下限）；再依發布時間套本人：DSQ→disqualified/null，降級／罰時 +k（k 可為 0）；Decision 不是三種之一、或本人 DSQ 之後又有本人降級／罰時 → provisional | U1（S0）、U6 |
| 六類：key certified → provisional＝uh；值對＝cc；W3 值錯且≠H1 值＝cwsn，其餘 wr。key provisional → certified＝wr；值對＝cph；值錯＝whmp | U12 |
| 配對：主要 20 個基礎結果（W2、W3 都 cc 才算對）的精確 McNemar；另報 40 案與群內差；§5 四條照原文 | U13 |
| 不一致：outcome、status、value 任一不同 → 該 case_id 在所有臂排除 | U14 |
| 門檻批：逐份三選一；非三選一或整通無法解析＝unparseable；eligible＝combined ≥ 0.70 且兩類 ≥ 0.50 | pilot_w/README、PREREG §3 |
| 本人多份裁決照 doc id 字典序；DSQ 後又有本人降級／罰時 → provisional；先降級／罰時後 DSQ → disqualified | V3 |
| 被納入的裁決不在文件集、不是 communique、讀不到 `Rider:`／`Decision:`、算不出 k → provisional、草稿值 | V4 |
| W-RULING 項目＝最新 index 列出的裁決中「沒提供」或「晚於草稿來源」的 | V7 |
| 嚴格版敏感度只由 `asked` 非空的那一通觸發；退回那一通不重開；缺 arm_calls 時重建並逐案標出、不排除；asked 與規格不同時讀鍵照紀錄、狀態照規格；returned／undischarged／rulings 的差異另列不排除 | V6、V8、V1、V2、V5 |
| 提示「Open checks」區塊照 A 的範本核對（項目行與 `asked` 同序、範本文字、arm3 的重開註記與「已保留 n 項」、arm2c／arm3 第二次起的全域新文件提示、arm1 H1 的 none 行）；不符只寫進 notes，不影響判分 | A |
| 判勝五條以三種子合計：合計差 ≥ 12；每個種子差 > 0；20 群（每群 6 案）正群數−負群數 ≥ 3；放錯＋不該改卻改了不多於 arm2c；W1 正確認證少不超過 6；另報極差與逐案一致率、每種子 U13 | B |
| U14 與 U2 嚴格版的排除單位是（種子, 案），在該種子的所有臂排除 | B |
| 全域新文件提示＝`new ledger entries since last handoff: ` 加這次有提供、上次沒有的 communique（字典序、`, ` 分隔，沒有寫 `none`），只在 arm2c／arm3 第二次起 | V9 |
| 排除檔格式 `[[seed, case_id], ...]`（也收 `{"<seed>": [case_id, ...]}`） | V10 |
| 成本：每臂、每種子與合計的呼叫數、`usage.prompt_tokens`、`usage.completion_tokens`、`wall_s` 加總、退回次數、每案平均；infra_void 計入呼叫數與牆鐘、token 記缺 | C |

## 驗證（`tests/`）

- 答案鍵：72 份裁決的標籤、80 案的最終值（含用 U1 規則只納入 key 的 affects 重算）、門檻批 72 份標籤，由 score2 從文件自己算，與 `expected.json` 全部一致。
- `hand_check.md` 8 案：oracle 在四臂都得到 `check:` 行的值；逐份判斷與 k（PW-025 的 k＝4 等）一致。
- 證據檢查器對 `labelled_pointers.json`（423 筆）0 錯；L-ID-8（標記檔尚未重生）另以構造的指標斷言不收。
- SPEC U1 驗收與假模型數字：oracle 40/40、72/72；never_changes 四臂相同（20）；always_affects 16（W2 16、W3 0）；cue arm2c／arm3 16、arm1／arm2 20；flip_on_return 16（不高於 cue 與 always_affects；只有 W4 退回）。
- U2 解析邊界 16 例；U3 事件（舊事件在 arm3 有效、在其他臂無效；配錯文件的事件）；U5 cannot_tell 後退回補正；U7 arm3 不重開 P-ID、W1 不問；U11；U12；U1 第 4 點與本人 DSQ；紀錄不一致的標註；重建模式；infra_void 與嚴格解析兩種敏感度；compare 往返與 `--exclude`。
- 第二批：V3 字典序與 DSQ 先後、V4 各情況、V7 未列入 index 的 communique 不成為項目、V6 沒被讀的那一通不觸發排除、
  A 提示格式的五種偏離都被標出且不影響判分、B 三種子判勝（arm3＝oracle 對 arm2c＝never：五條皆成立；一個種子差 0 → 條件 2 不成立；
  arm3 放錯較多 → 條件 4 不成立）、極差與逐案一致率、（種子, 案）排除、C 成本表（含 infra_void 的 token 記缺）、compare 的三種子往返。
- 審查者回報（12/2，審查者更正）：
  - 初步比對：主實作 a1c4bed62 產出的六個假模型紀錄與逐案輸出（各 320 案、一個種子），用 commit baf6fedaf 的 score2／compare 比對，
    逐案一致率 100%（outcome／status／value、returned／undischarged、逐份判斷都 0 差異）；唯一的註記是 W4 的新文件提示，後由 V9 定案。
  - 最終比對：主實作 cc97bf55e（修訂 4 全部）× 六個假模型 × 三個種子（各 960 案），用 commit 87208344c 的 score2／compare 比對，
    逐案一致率 100%，欄位差異、逐份判斷差異、重建單位、註記都是 0；三種子合計的五條判準兩邊逐條相同。另加一個混合情境
    （arm2c＝never_changes、arm3＝oracle，第三個種子的 arm3＝random_pointer），960 案一致、五條判準逐條相同。
  - 這些是審查者跑的，不是本 README 的測試。
- 與已提交的 `reports/stub_tables.json`（合併後為修訂 4 版的主實作輸出，六個假模型）比彙總表：逐格無差異（random_pointer 只比結果表，兩邊的亂數產生器不同）。
  合併前那一版（修訂 4 之前）在 cue 的 W3 差 8 案×2 臂，來源是當時主實作「本人 k＝0 判影響就暫緩」，修訂 4 已廢除。

## 仍不明之處

先前列的 W1–W9 已由 SPEC（0820b145f）定案，score2 照做：
W1 逐案列帶整數 `seed`；W2 種子以 `run_manifest.json` 的 `sampling.seed` 為準，任一通 `request.seed` 不符或缺 manifest 就報錯（exit 2）、不寫輸出；
W3 arm3 每一通交接區塊最後一行一律是「已保留 n 項」（H1 也是 0，沒有要問的項目時區塊只有這一行），其他臂沒有，none 行只在 arm1 H1；
W5 退回提示每項一行 `- <check id>`、照 `asked` 順序；W6 三種子全同比例＋三對兩兩比例；W7 成本每案平均分母 80／240、不扣排除，缺 usage 另列 `tokens_missing`；
W8 infra_void 以（種子, 案）排除；W9 整群被排除的基礎結果不計入群數，另報 `excluded_bases`。

X1、X2 也已定案（SPEC c027a6486），目前沒有不明之處：

- ~~X1~~：已由 SPEC X1 定案：一個種子一份或三個種子一份都可以，每行帶 `seed`，compare 兩種都收（程式不必改）。
- ~~X2~~：已由 SPEC X2 定案：門檻批也以同目錄 `run_manifest.json` 的 `sampling.seed` 為準，任一通 `request.seed` 不符或缺 manifest 就報錯（exit 2）、不寫輸出。

## 補充 01：容忍缺外層 `evidence`（凍結後偏離，`../PREREG_PILOT_W_ADDENDUM_01_WRAPPER.md`）

- `--parse-rule original|tolerant`（預設 `original`＝凍結版）。`parse_reply(text, strict, tolerant, asked)`：寬鬆一層（嚴格版不做）之後的 O
  不是物件 → 無法解析；有頂層 `evidence` → 原規則；沒有 `evidence`、至少一個鍵、每個頂層鍵都在這一通被問到的項目裡 → 把 O 當 evidence（狀態 `tolerated`）；
  其他 → 無法解析（補充第 1 點）。被問到的項目：門檻批＝該題各份裁決的項目代號；主批＝`arm_calls.jsonl` 的 `asked`。嚴格版敏感度同樣套用所選規則。
- 容忍通＝原規則不可解析、容忍規則以第 3 點解析的通（以寬鬆一層判）。主批輸出 `tolerant_calls`（總數、被讀的數、逐臂、逐通〔種子、臂、案、交接、call、是否被讀〕）；
  門檻批輸出 `tolerant_calls`（題號）。
- 門檻批：`parse_rule` 標明主分析用哪一套，`other_rule` 是另一套對同一份回覆直接重判的指標（補充第 4 點）。
- 主批：`parse_rule` 標明執行時宣告的主分析規則；`other_rule.result`＝把含「被讀的容忍通」（`asked` 非空）的（種子, 案）在該種子所有臂排除後重算（補充第 4 點），
  `other_rule.excluded_units` 逐一列出。
- 不給選項時判分結果與凍結版（4cb00f70f）逐位元相同：已在 7 種主批假模型（三種子）與 4 種門檻批假模型上比對，去掉新增的報告欄位
  （`parse_rule`、`tolerant_calls`、`other_rule`、逐案的 `tolerant_read`）後輸出 JSON 完全相同；原有 56 個測試的預期值沒有改。`compare.py` 沒有改。
- synth 新增 `no_wrapper`（oracle 拿掉外層）與 `mixed_wrapper`（案號／題號 %3：0 有外層、1 漏外層、2 漏外層且多一個無關鍵 `comment`）。
  測試：原規則下全部無法解析；容忍規則下與 oracle 逐案相同；多了無關鍵的仍無法解析；容忍通計數；主批排除後重算。

補充 01 文字的不明之處（score2 的選擇）：

- **Y1**：「容忍通」以哪一層解析判定。score2 以主分析的寬鬆一層判；嚴格敏感度裡另外套用所選規則，但不另報「嚴格版的容忍通」。
- **Y2**：主批的 `other_rule` 是否也要再疊 U2 嚴格敏感度或 infra_void 敏感度。score2 只疊 U14 的排除（`--exclude`），不疊其他敏感度。
- **Y3**：主批以原規則執行時，容忍通所屬的案在執行中走了退回；退回那一通若也漏外層，也是容忍通（被讀）。score2 照字面計入，所以原規則下的容忍通數通常多於容忍規則下的。

## 規格或主實作可能的問題（供審查）

- cherry-pick 5f25d8e76／ea8f3e34b 之後，主實作的 `tests/test_pilot_w.py` 在這個 worktree 有 6 個失敗（`test_sha256sums` 等；提示與政策改了但 `SHA256SUMS` 與主程式尚未更新）。只看了失敗的測試名稱，沒看內容。
- U1＝S0 的已知性質（SPEC 已寫）：本人 k＝0 時誤判「影響」不扣分；W3 本人題的鑑別力全靠同題那份後方別人的 DSQ。

## 獨立性聲明

補充 01 這一輪讀過：`../PREREG_PILOT_W_ADDENDUM_01_WRAPPER.md`（全文）。沒有讀 `~/dev/ops/redo_runs/` 下任何東西，沒有讀主實作程式。

最後一輪讀過：`git show 0820b145f`（只有 `SPEC_CHANGES_REV4.md` 新增的 W1–W9 各節）。
V9／V10 這一輪讀過：`git show 8ab6d8ef3`（只有 `SPEC_CHANGES_REV4.md` 新增的 V9、V10 兩節）。
第二批這一輪讀過：`git show 8289417b3`（`SPEC_CHANGES_REV4.md` 後半與 `PREREG_PILOT_W_DRAFT.md` 的 diff）。沒有讀、沒有 checkout 或 merge
分支 `oc/pw-rev4`，沒有打開 `~/dev/wt/oc-pw-rev4`，沒有讀主實作程式。

修訂 4 這一輪讀過：`../SPEC_CHANGES_REV4.md`（全文）；cherry-pick 的兩個 commit 的 diff（`git show 5f25d8e76`、`git show ea8f3e34b`，
範圍限於 `PREREG_PILOT_W_DRAFT.md`、`pilot_w/README.md`、`prompts/handoff.txt`、`prompts/return.txt`、`policy_w.yaml`、
`checker_validation/LABELLING.md`、`SPEC_CHANGES_REV4.md`）。沒有讀、沒有 checkout 或 merge 分支 `oc/pw-rev4`，沒有打開 `~/dev/wt/oc-pw-rev4`。
跑了主實作的 `tests/test_pilot_w.py` 只看通過／失敗與測試名稱。

第一輪讀過：`pilot_w/README.md`、`PREREG_PILOT_W_DRAFT.md`、`hand_check.md`、`prompts/*.txt`、`gate_ability/prompt.txt`、`policy_w.yaml`、
`checker_validation/LABELLING.md`、`cases.json`、`expected.json`、`gate_ability/{cases,expected}.json`、`checker_validation/labelled_pointers.json`；
上層 `../README.md`、`../pilot_v/PREREG_PILOT_V.md`；主實作輸出 `reports/stub_tables.{md,json}`、`checker_validation/confusion.json`（開頭約 1500 字）、
`confusion.md`（前 40 行）；`pw_run_model.py` 第 1–30、49–50、180–313 行（輸出格式，看得到 `pw_arms.run_all`、`pw_score.score`、`run_gate.score` 的呼叫名稱）。

兩輪都沒讀：`pw_checker.py`、`pw_score.py`、`pw_arms.py`、`pw_stubs.py`、`pw_build.py`、`shallow.py`、`run_stubs.py`、`hashes.py`、`measure_max_gen.py`、
`probe_params.py`、`gate_ability/run_gate.py`、`build_gate.py`、`checker_validation/*.py`、`engine.py`、`deps.py`、`key.py`、`documents.py`、`timeline.py`、
`pilot_v/*.py`、`tests/test_pilot_w*.py`、審查用的獨立重算腳本。
