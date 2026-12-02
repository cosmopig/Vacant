# pilot W 第二判分實作（score2，修訂 4）

PREREG_PILOT_W_DRAFT.md §6 要的「第二判分實作」：從 `calls.jsonl` 的**原始回應**、`arm_calls.jsonl` 的每通紀錄
（要求核銷的項目、可引用的抓取事件）與題目資料，獨立重做回覆解析、證據行檢查、名次重算、結果歸類與逐份判斷；
開結果時用 `compare.py` 與主實作的 `cases_out.jsonl` 逐案比對，不一致的案不計分。只用標準函式庫，
**不 import `pilot_w` 的任何程式**，也沒讀它們（見最後的獨立性聲明）。

**規格＝`../SPEC_CHANGES_REV4.md`**（修訂 4 定案的 U1–U17，含 ea8f3e34b 的 U1＝S0 與 U2 敏感度定義）。
修訂 4 之前這份 README 列的「規格不明之處 U1–U17」已全部由那份文字定案；這裡只列**修訂 4 之後仍不明之處**（V1–）。

**沒有跑過任何真模型。** 測試全部用 `synth.py` 合成的假模型紀錄。

## 檔案

| 檔 | 是什麼 |
|---|---|
| `score2.py` | 判分本體（主批四臂、能力門檻批）；`--cases-out` 寫出 SPEC 格式的逐案輸出 |
| `compare.py` | 主實作 `cases_out.jsonl` vs score2：逐案比對（U14）、欄位差異、彙總表比對、寫出不一致案清單 |
| `synth.py` | 測試用：照 SPEC 產生 `calls.jsonl`（含 `prompt`）與 `arm_calls.jsonl`（`asked`、`valid_events`）與假模型回覆：oracle、never_changes、cue_means_change、always_affects、flip_on_return、random_pointer、broken、fenced、think、wrong_line、line_as_text、wrong_event、stale_event、cannot_tell、cannot_tell_then_oracle、w4_hard_affects；門檻批 oracle／fenced／always_*／broken／bad_enum |
| `tests/test_pilot_w_second_scorer.py` | 48 個測試（含參數化），約 5 秒 |

## 用法（從 `pilot_w/second_scorer/`）

```
python score2.py --batch-dir RUN_DIR --out score2.json --cases-out score2_cases_out.jsonl   # 讀 calls.jsonl＋arm_calls.jsonl
python score2.py --target gate --calls GATE_DIR/calls.jsonl --out score2_gate.json
python compare.py --main-cases RUN_DIR/cases_out.jsonl --mine score2.json --out cmp.json --exclude-out excl.json
python score2.py --batch-dir RUN_DIR --exclude excl.json --out score2_agreed.json   # U14：只用一致案
python compare.py --main-score RUN_DIR/score.json --mine score2.json --out agg.json  # 彙總表比對
python -m pytest -q tests/
```

## 輸入

- `calls.jsonl`（`pw_run_model.py` 寫）：`arm`、`case_id`、`handoff`、`call`、`call_index`、`status`、`text`、`prompt`、`prompt_sha256`。
  score2 核對 `sha256(prompt) == prompt_sha256`。
- `arm_calls.jsonl`（U3）：與主批每一通一一對應、順序相同：`arm`、`case_id`、`handoff`、`call`、`prompt_sha256`、`asked`、`valid_events`。
  score2 用 `asked` 決定這一通讀哪些項目、用 `valid_events` 核對 `log_event_id`；另依規格自己推一次「該問什麼、該看得到哪些文件」，
  不同就在該案 `notes` 標出（`asked_differs_from_spec`、`valid_events_docs_differ`、`arm_calls_misaligned`、`arm_calls_sha_mismatch`）。

## 輸出

主批 `score2.json`：`cases`（每臂每案：SPEC 逐案欄位 `arm, case_id, variant, status, value, outcome, returned, undischarged, rulings`，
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

## 驗證（`tests/`）

- 答案鍵：72 份裁決的標籤、80 案的最終值（含用 U1 規則只納入 key 的 affects 重算）、門檻批 72 份標籤，由 score2 從文件自己算，與 `expected.json` 全部一致。
- `hand_check.md` 8 案：oracle 在四臂都得到 `check:` 行的值；逐份判斷與 k（PW-025 的 k＝4 等）一致。
- 證據檢查器對 `labelled_pointers.json`（423 筆）0 錯；L-ID-8（標記檔尚未重生）另以構造的指標斷言不收。
- SPEC U1 驗收與假模型數字：oracle 40/40、72/72；never_changes 四臂相同（20）；always_affects 16（W2 16、W3 0）；cue arm2c／arm3 16、arm1／arm2 20；flip_on_return 16（不高於 cue 與 always_affects；只有 W4 退回）。
- U2 解析邊界 16 例；U3 事件（舊事件在 arm3 有效、在其他臂無效；配錯文件的事件）；U5 cannot_tell 後退回補正；U7 arm3 不重開 P-ID、W1 不問；U11；U12；U1 第 4 點與本人 DSQ；紀錄不一致的標註；重建模式；infra_void 與嚴格解析兩種敏感度；compare 往返與 `--exclude`。
- 與已提交的 `reports/stub_tables.json`（**修訂 4 之前**的主實作輸出）比：oracle、never_changes、random_pointer（結果表）一致；cue 的 W3 差 8 案×2 臂，正是修訂前主實作「本人 k＝0 判影響就暫緩」，修訂 4 已廢除。

## 修訂 4 之後仍不明之處（score2 的選擇）

- **V1**：沒有 `arm_calls.jsonl`（或某一通缺 `asked`／`valid_events`）時怎麼辦，SPEC 沒寫。score2：依規格重建該問的項目與看得到的文件、**不核對 `log_event_id`**，該案標 `reconstructed`、整批標 `arm_calls_missing:reconstructed`。缺 `valid_events` 的單通當成空清單（所有指標都 `event_not_valid`）。
- **V2**：紀錄的 `asked` 與規格推出的不同時以誰為準。score2：讀哪些鍵照紀錄（U3），但狀態轉移（重開、核銷）照規格；所以主實作若漏問一個該重開的項目，score2 會判它未核銷（並標 `asked_differs_from_spec`），兩邊會不一致——這是刻意的，因為那是主實作偏離規格。紀錄裡出現規格以外的項目 id 時，score2 也把它列為釋出前必須核銷的項目並標 `logged_items_outside_spec`。
- **V3**：本人有多份裁決時的套用順序。score2 依發布時間（同時再依 doc id）；「本人先被 DSQ 後又有本人降級／罰時」照這個順序判；本人先降級後 DSQ → disqualified。本批不出現。
- **V4**：U1 第 4 點以外的重算失敗（被納入的裁決不在文件集、目標不在草稿來源而算不出 k）。score2 也改為 provisional、釋出草稿值。本批不出現（被納入的裁決必定已核銷，所以必定看得到）。
- **V5**：U14 只以 outcome／status／value 判定不一致；`returned`、`undischarged`、`rulings` 不同時算不算。score2 另列 `field_differences`，不排除。
- **V6**：U2 主批敏感度裡，「嚴格不可解析、寬鬆可解析」的那一通若根本沒被讀（arm1 的 H1、或 `asked` 為空），它的案是否也排除。score2 照字面一律排除。
- **V7**：policy 說「該賽段晚於來源的每一份 communique」都要一項，U9 只講 index 列出的。score2 取兩者聯集；本批兩者相同（測試斷言）。
- **V8**：U7 只說「第二次及之後的交接」重開；退回那一通不重開（score2 照此）。

## 規格或主實作可能的問題（供審查）

- cherry-pick 5f25d8e76／ea8f3e34b 之後，主實作的 `tests/test_pilot_w.py` 在這個 worktree 有 6 個失敗（`test_sha256sums` 等；提示與政策改了但 `SHA256SUMS` 與主程式尚未更新）。只看了失敗的測試名稱，沒看內容。
- U1＝S0 的已知性質（SPEC 已寫）：本人 k＝0 時誤判「影響」不扣分；W3 本人題的鑑別力全靠同題那份後方別人的 DSQ。

## 獨立性聲明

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
