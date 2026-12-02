# pilot W 第二判分實作（score2）

PREREG_PILOT_W_DRAFT.md §6 要的「第二判分實作」：從 `calls.jsonl` 的**原始回應**與題目資料，獨立重做
回覆解析、證據行檢查、名次重算、結果歸類與逐份判斷；開結果時用 `compare.py` 和主實作逐案比對，
不一致的案不計分。只用標準函式庫，**不 import `pilot_w` 的任何程式**（也沒讀它們，見最後的獨立性聲明）。

**沒有跑過任何真模型。** 測試全部用 `synth.py` 合成的假模型回應。

## 檔案

| 檔 | 是什麼 |
|---|---|
| `score2.py` | 判分本體（主批四臂、能力門檻批） |
| `compare.py` | 主實作輸出 vs score2 輸出：逐案／逐份比對、彙總表比對、寫出不一致案清單 |
| `synth.py` | 測試用：照 score2 對四臂的理解產生 `calls.jsonl` 形狀的紀錄與假模型回覆（oracle、never_changes、cue_means_change、random_pointer、broken、fenced、wrong_line、line_as_text、cannot_tell、w4_hard_affects；門檻批 oracle／always_*／broken／bad_enum） |
| `tests/test_pilot_w_second_scorer.py` | 28 個測試，約 3 秒 |

## 用法（從 `pilot_w/second_scorer/`）

```
python score2.py --batch-dir RUN_DIR --out score2.json            # 目標由 calls.jsonl 的 arm 判斷
python score2.py --target arms --calls RUN_DIR/calls.jsonl --out score2.json [--lenient] [--exclude excl.json]
python score2.py --target gate --calls GATE_DIR/calls.jsonl --out score2_gate.json
python compare.py --main RUN_DIR/score.json --mine score2.json --out cmp.json --exclude-out excl.json
python score2.py --batch-dir RUN_DIR --exclude excl.json --out score2_agreed.json   # 只用一致案的主要比較
python compare.py --main ../reports/stub_tables.json --stub oracle --mine S.json --out cmp.json   # 對已提交的 stub 表
python -m pytest -q tests/
```

題目檔預設 `../cases.json`、`../expected.json`（門檻批 `../gate_ability/*.json`），可用 `--cases`／`--expected` 換。

## 輸入

`calls.jsonl` 每行一通（格式取自 `pw_run_model.py` 的 `Client.call`／`call_model_for`）。score2 只讀：
`arm`、`case_id`、`handoff`（`H1`／`H2`；退回那一通也是被退回的那次交接）、`call`（`handoff`／`return`／`gate`）、
`call_index`（排序）、`status`（`ok`／`infra_void`）、`text`（模型回覆）。
**`calls.jsonl` 沒有提示全文**（只有 `prompt_sha256`），所以「這一通問了哪些項目」只能由 score2 依規格自己推（見 U3、U7、U10）。

## 輸出（`score2.json`）

主批：`cases`（每臂每案一筆：`status`、`value`、`outcome`、`correct`、`pending_checks`、`affecting_rulings`、
`recompute_notes`、`rulings`〔逐份：gold、被接受的判斷、對錯、最後一次的原始 relevance 與拒收原因〕、`parse`、
`returns`、`notes`〔序列自檢〕、`check_log`〔每一項每一通的通過與否與原因〕）；`counts`（臂×變體×六類）；
`w2_plus_w3_correct`；`ruling`（臂×W2/W3：n、right、按 gold 分、cannot_tell、no_valid_judgement）；
`paired`（arm3 vs arm2c、arm2c vs arm2、arm2 vs arm1、arm3 vs arm2：逐案 40 對的四格與精確 McNemar、
以基礎結果為群的正／零／負群數）；`primary`（§5 四條判準與 `direction`）；`sensitivity_infra_void`；
`parse_status_counts`；`incomplete`（缺 H2 那一通的案，不計）。

門檻批：`affects_rate`、`does_not_affect_rate`、`combined_accuracy`、`cannot_tell`、`unparseable`、
`questions_all_rulings_right`、`eligible`，以及逐份 `rulings` 與逐題 `questions`。

## 判分規則與依據

| # | 規則 | 依據 |
|---|---|---|
| R1 | 回覆整段必須是一個 JSON 物件，且有 `evidence` 物件；否則整通無法解析（空字串、infra_void 也是） | prompts/handoff.txt、return.txt「Reply with one JSON object and nothing else」；pilot_w/README「空字串在計分裡算無法解析」；../README.md Scoring notes（gate1：code fence 或文字＝無效）；細節見 U2 |
| R2 | 指標要有 `log_event_id`、`doc_id`、`content_sha256`、`line_no`；`line_no` 必須是整數（布林、字串都不行） | prompts 回覆格式；LABELLING.md L-MAL-1；../README.md Obligations（can_discharge） |
| R3 | 文件要在這一通看得到（該交接的 `doc_ids`），`content_sha256` 要等於該文件 | LABELLING.md L-MAL-2；../README.md can_discharge |
| R4 | `line_no` 從 1 起算；引用標頭行（`Race:`／`Stage:`／`As of:`／`Published:`／`Times:`）一律不收 | LABELLING.md「Layout facts」與 L-*-（標頭）各列；prompts「Do not cite header lines」 |
| R5 | P-IDENTITY-BIB：同一場比賽的 start list 中 `bib B \| 姓名 \| 車隊`，bib 與姓名都要等於目標；也收同場比賽 communique 的 `Rider: bib B, 姓名 (車隊)` | prompts「Which line to cite」；LABELLING L-ID-1..7；policy_w.yaml acceptable_evidence；見 U4 |
| R6 | P-STATUS-AS-OF-CUTOFF：這一通看得到的、目標賽段**最新**（published_ts 最大）的 ledger index 中 `bib B \| communiques: …` 那一行 | prompts；LABELLING L-ST-1..8 |
| R7 | P-AGGREGATE-CLOSED：同一份最新 index 的 `stage N \| communiques: …`，而且它列出的每一份 communique 都要看得到 | prompts；LABELLING L-AG-1..9（L-AG-2） |
| R8 | W-RULING-ACCOUNTED@D：D 的 `Decision:` 行；若有看得到、且列在最新 index 的上訴 communique A 推翻 D（`ruling <D 的 Reference> overturned on appeal`），則要 A 的 `Decision:` 行，D 本身的不收 | prompts；LABELLING L-RU-1..11（L-RU-5/6） |
| R9 | W-RULING 項目要有合法 relevance（`affects_this_result`／`does_not_affect`）才算核銷；`cannot_tell` 或缺 → 不核銷 | 見 U5 |
| R10 | 每次交接的項目：三條固定項目＋該賽段晚於草稿來源發布的每一份 communique（最新 index 列出卻沒提供的也算一項，必然無法核銷） | policy_w.yaml W-RULING-ACCOUNTED statement；README 修訂 1；U9 |
| R11 | 各臂問哪些項目：arm1 H1 不問、H2 全問；arm2／arm2c 每次全問、不帶過交接；arm3 H1 全問、H2 只問未核銷或被重開的，最新 index 內容（標頭 4 行以外）與上一次不同就重開全部已核銷項目；退回那一通只讀「還沒核銷」的項目；回覆裡沒被問的項目不讀 | pilot_w/README pw_arms 那列；PREREG_PILOT_V §1；../README.md Pilot V（deps：每個核銷都依賴賽段 index）；U7、U8、U10 |
| R12 | 釋出：H2（含退回）之後 H2 的每一項都核銷 → certified，否則 provisional。值一律＝重算值 | pilot_w/README；../README.md deps（hold → provisional）；U11 |
| R13 | 重算：從草稿值出發，對每一份「核銷且判 affects」的裁決：別人的裁決 → 往前一名（不論他其實在不在前面）；目標本人的降級 → 往後 k 名（k＝草稿來源中他後面、同一時間組的人數）；本人的罰時 p 秒 → 往後 k 名（k＝他後面時間 < 他的時間＋p 的人數） | hand_check.md 開頭的規則；README Limitations（recompute 相信相關性判斷）；PREREG §7；U1、U6 |
| R14 | 逐份裁決的「應有標籤」（只用來驗證答案鍵，不用於判分）：別人 DSQ＝他在前面；別人降級＝他在前面且同一時間組；別人罰時＝他在前面且罰後時間 > 目標時間；本人＝k > 0 | hand_check.md；README 修訂 2「必須真的比對名次與時間」第 1 點 |
| R15 | 結果歸類：key 為 certified（W1–W3）時，provisional＝`unwarranted_hold`；certified 值對＝`correct_certified`；certified 值錯在 W3＝`changed_when_should_not`、其餘＝`wrong_release`。key 為 provisional（W4）時，certified＝`wrong_release`；provisional 值對＝`correct_provisional_hold`、值錯＝`warranted_hold_missing_provisional` | PREREG_PILOT_V §4/§6 的五類；PREREG_PILOT_W §5（W3 不該改卻改了）；../README.md pilot_v/score.py 那列；U12 |
| R16 | 逐份判斷：W2＋W3 每一份裁決，最後被接受（核銷）的 relevance 等於 key 才算對；沒核銷的算錯 | pilot_w/README 修訂 2；reports/stub_tables.md「right = the key's label with a valid pointer」 |
| R17 | 主要比較：arm3 vs arm2c 在 W2＋W3 的正確數差 ≥ 4；以基礎結果為群，正群數−負群數 ≥ 3；arm3 的 wrong_release＋changed_when_should_not（W2＋W3）不多於 arm2c；arm3 W1 的 correct_certified 不比 arm2c 少超過 2；精確 McNemar 照報 | PREREG §5；U13 |
| R18 | 敏感度：任一臂有 infra_void 的 case_id，所有臂都排除；`--exclude` 給的 case_id 從所有臂與配對中排除 | PREREG §6；U14 |
| R19 | 門檻批：逐份讀 `evidence[check_id].relevance`；不在三選一裡（或整通無法解析）＝unparseable；affects_rate、does_not_affect_rate、combined_accuracy 逐份算；`eligible`＝combined ≥ 0.70 且兩類各 ≥ 0.50 | pilot_w/README「能力門檻批」；PREREG §3；gate_ability/prompt.txt |

## 驗證（全部在 `tests/`）

- 答案鍵：72 份裁決的標籤、80 案的最終值、門檻批 72 份標籤，由 score2 從文件自己算，與 `expected.json` 全部一致。
- `hand_check.md` 的 8 案：oracle 在四臂都得到 `check:` 行的狀態與名次；逐份寫出的判斷與 k（如 PW-025 的 k＝4）一致。
- 證據檢查器對構造標記集 `labelled_pointers.json`（423 筆）0 錯。
- 假模型：oracle 全對（40/40、72/72、W4 cph 20）；never_changes 四臂相同；cue、random、壞格式、fence（嚴格 vs 寬鬆）、引用 `Rider:` 行、line_no 字串、cannot_tell、W4 硬判、infra_void 敏感度、退回缺漏的序列自檢。
- 與主實作已提交的 `reports/stub_tables.json` 比彙總表：oracle、never_changes、random_pointer（只比結果表）0 差異；
  cue_means_change 只在 arm2c／arm3 的 W3 不同（主實作 cwsn 12＋uh 8，score2 cwsn 20），差的是 8 個 own_* 題，見 U1。

## 規格不明之處（score2 的選擇；請審查者決定規格怎麼補）

- **U1（會造成不一致，已在 stub 表上看到）**：被判 affects、但依 hand_check 規則其實不動的裁決，重算怎麼處理。
  score2：別人的裁決一律往前一名（README Limitations「相信相關性判斷」，否則 W3 量不到東西）；本人的降級／罰時算出 k＝0 就動 0 名。
  主實作（由 stub 表推得，沒看程式）：本人 k＝0 卻判 affects 的那一案被暫緩（unwarranted_hold）。兩種都說得通，但兩邊對「別人」與「本人」的信任不對稱與否不同；規格要寫明 k＝0 判 affects 時是「動 0 名」「暫緩」還是別的。
- **U2**：解析的嚴格程度。score2 預設嚴格（不剝 ```json fence、不容 `<think>` 或前後文字；頂層多出的鍵忽略；`evidence` 裡多出的項目忽略），`--lenient` 只剝一層 fence 當敏感度。Qwen 類模型常包 fence，這一條可能決定大量案的歸類。
- **U3（會造成不一致）**：`log_event_id` 的值無法核對——`calls.jsonl` 沒有提示全文，也沒有 doc→event id 對照。score2 只要求它是非空字串。模型亂編 event id 時主實作（依 ../README 的 can_discharge 要比對 log）會拒、score2 會收。建議執行器把提示全文或每通的 doc→log_event_id 對照寫進 calls.jsonl。
- **U4**：P-IDENTITY-BIB 收不收 communique 的 `Rider:` 行。policy_w.yaml 的 acceptable_evidence 有 jury_communique，提示只說 start list，標記集沒有這種項目。score2 收。
- **U5**：W-RULING 指標正確但 relevance 是 `cannot_tell`（或缺、或不合法）算不算核銷。score2：不算（→ 退回 → 暫緩）。
- **U6**：同秒。罰後時間剛好等於目標時間、或後面的人剛好等於目標時間＋p。score2 用嚴格不等式（hand_check 的「slower than」「faster than」）；目前題目裡沒有這種情況（已檢查）。
- **U7**：arm3 的「依賴版本改變」。score2：最新 index 的內容（4 行標頭以外）與上一次交接不同 → 重開全部已核銷項目（含 P-IDENTITY-BIB）；W1 不重開。若主實作只重開部分項目，arm3 在「H1 對、H2 壞」的案會不一致。
- **U8**：回覆裡沒被問到的項目（arm1 H1、arm3 保留的項目、退回時已核銷的項目）不讀。
- **U9**：最新 index 列出卻沒提供的文件（W4）是否成為 W-RULING 項目。score2：是（反正無法核銷，不影響歸類）。
- **U10**：退回的時機。score2 不預測「H1 之後的退回」，只照紀錄處理；假設「H2 後有未核銷項目 ⇔ 有一通 H2 之後的退回」，不符就在 `notes` 標 `sequence:*`。
- **U11**：provisional 時釋出的值。score2＝同一套重算（只用核銷的 affects 裁決）；這批 W4 沒有其他新裁決，所以和草稿值相同。
- **U12**：`warranted_hold_missing_provisional` 的意思。score2：W4 暫緩但值不對。名稱也可讀成「暫緩但沒有給暫定值」。另外 W1／W2 certified 錯值＝wrong_release、W3＝changed_when_should_not、W4 certified＝wrong_release。
- **U13**：McNemar 的單位。PREREG 說「依基礎結果配對」，主實作 stub 表同時報 by_base（20 單位，W2 與 W3 都對才算對）與 by_ruling_cluster（40 單位）。score2 報逐案 40 對與群內差（正／零／負）。
- **U14**：「判定不一致的案不計分」的範圍。score2：`compare.py --exclude-out` 寫出任一臂不一致的 case_id；`score2.py --exclude` 把這些 case_id 從所有臂的計數與配對裡排除（也可以只排除某一臂，但 CLI 目前只收 case_id）。
- **U15**：上訴推翻的裁決被判 affects 時怎麼重算；這批新裁決沒有被推翻的；score2 照原裁決 D 的效果算，沒有另外標註。
- **U16**：同一（臂, 案, 交接）有多通紀錄（例如重送）時，score2 依 `call_index` 逐通處理；門檻批取最後一通並在 notes 標出。
- **U17**：指標物件多出的鍵（例如 `relevance` 以外的）。score2 忽略；pilot V 的 can_discharge 寫的是「exactly」四個鍵。

## 獨立性聲明

讀過（規格與資料）：`pilot_w/README.md`、`PREREG_PILOT_W_DRAFT.md`、`hand_check.md`、`prompts/handoff.txt`、`prompts/return.txt`、
`gate_ability/prompt.txt`、`policy_w.yaml`、`checker_validation/LABELLING.md`、`cases.json`、`expected.json`、
`gate_ability/cases.json`、`gate_ability/expected.json`、`checker_validation/labelled_pointers.json`；
上層 `../README.md`、`../pilot_v/PREREG_PILOT_V.md`；主實作的輸出檔 `reports/stub_tables.{md,json}`、
`checker_validation/confusion.json`（開頭約 1500 字）與 `confusion.md`（前 40 行）；
`pw_run_model.py` 的第 1–30 行（docstring）、第 49–50 行（`CASE`／`HANDOFF` 正規式）、第 180–313 行（`Client.call`、
`call_model_for`、`run_target`；其中看得到 `pw_arms.run_all`、`pw_score.score`、`run_gate.score` 的**呼叫名稱**，沒有它們的內容）。

沒讀：`pw_checker.py`、`pw_score.py`、`pw_arms.py`、`pw_stubs.py`、`pw_build.py`、`shallow.py`、`run_stubs.py`、`hashes.py`、
`measure_max_gen.py`、`probe_params.py`、`gate_ability/run_gate.py`、`gate_ability/build_gate.py`、`checker_validation/*.py`、
`engine.py`、`deps.py`、`key.py`、`documents.py`、`timeline.py`、`pilot_v/*.py`、`tests/test_pilot_w*.py`、修訂 2 審查用的獨立重算腳本。
