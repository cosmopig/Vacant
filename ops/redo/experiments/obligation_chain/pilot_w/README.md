# Pilot W: model cites, program computes; validated checker; null controls; attention-cue arm

**Nothing in pilot W was run against a model.** Every arm takes an injectable
`call_model(prompt) -> str`; all commands and tests use the deterministic stubs in `pw_stubs.py`.
`pilot_v/` is not modified (its files and `SHA256SUMS` are frozen) and no shared module
(`engine.py`, `deps.py`, `key.py`, `documents.py`, `timeline.py`) was changed: everything new is in
`pilot_w/` and reuses the shared modules by import. Standard library only; tests use pytest.

| Path | What it is |
|---|---|
| `pw_build.py` | Seeded (20261201) generator. 20 base results, each on its own stage (no ruling document is shared by two base results) x W1 unchanged / W2 affects (8 x -1, 6 x -2 from two rulings, 6 x +k when the target is relegated) / W3 null (a ruling about a rider behind the target, or a time penalty that leaves a rider ahead) / W4 missing ruling (communique withheld, index lists it). Writes `cases.json` and `expected.json`; every case is asserted against the timeline key and against `recompute`. |
| `pw_checker.py` | `recompute(result, cited_rulings, documents)` (the released value, from cited ledger lines only), `supports_v3` (v2 plus race/stage of the cited document, latest index version, `ruling_accounted` for communique Decision lines incl. appeals), `can_discharge_v3`, `discharge_v3` (records the relevance judgement), `depends_on_w`, per-entry `W-RULING-ACCOUNTED@<doc>` obligations. |
| `policy_w.yaml` | Three of the four pilot-V rules (no `P-UNITS-FORMAT` since revision 1) plus `W-RULING-ACCOUNTED`. |
| `pw_arms.py`, `prompts/` | `arm1_final_only`, `arm2_checklist_each_handoff`, `arm2c` (arm2 + the line `new ledger entries since last handoff: <doc ids>`), `arm3_obligations` (persistent per-result obligations; reopened when a dependency version changes, with the same line as reason). One call per result per handoff, at most one return per result. The reply has only pointers and `affects_this_result / does_not_affect / cannot_tell`; any `value` in it is ignored. Every call's prompt size and sha256 is recorded. |
| `pw_stubs.py` | `oracle`, `cue_means_change`, `never_changes`, `random_pointer`. |
| `pw_score.py` | Pilot-V outcome classes plus `changed_when_should_not` (W3); primary table per arm x variant; paired helper by base result and by ruling cluster (exact McNemar); prompt-size summary. |
| `run_stubs.py` | Writes `reports/stub_tables.{md,json}` and checks the acceptance conditions. |
| `hand_check.md` | Eight worked cases (two per variant); a test compares them with the key. |
| `checker_validation/` | `build_set.py` + `LABELLING.md` (gold labels by construction, never by calling a checker), `labelled_pointers.json`, `validate.py` -> `confusion.{md,json}` (supports_v3 and v2), `replay_pilot_v.py` -> `replay/` (pilot-V pointers accepted by gate 1 and rejected by v2, by reason and batch, plus a seeded 60-item sample for labelling — done by one model, not a human, see `human_labels/README.md`; does not read `pilot_v/expected.json`). |
| `hashes.py`, `SHA256SUMS` | sha256 of the generated case files, prompts, policy and labelled set. |

## Commands (from `ops/redo/experiments/obligation_chain/`)

```
python pilot_w/pw_build.py                              # cases.json, expected.json
python pilot_w/checker_validation/build_set.py          # labelled_pointers.json
python pilot_w/hashes.py                                # SHA256SUMS (--check to verify)
python pilot_w/checker_validation/validate.py           # confusion.md / .json
python pilot_w/checker_validation/replay_pilot_v.py     # replay/replay_counts.*, replay_sample.jsonl
python pilot_w/run_stubs.py                             # reports/stub_tables.md / .json
python -m pytest -q tests/test_pilot_w.py               # about 5 s
```

## Acceptance of the design (stubs only)

The design is acceptable only if `cue_means_change` does not win on W2+W3 combined and
`never_changes` gives the same table in every arm; both are asserted in `tests/test_pilot_w.py`
and printed at the end of `reports/stub_tables.md`.

## 修訂 1：拿掉格式項目、寫明每一項要引用哪一種行、標記集補標頭行

為什麼：`checker_validation/human_labels/SUMMARY.md`（單一模型逐筆判讀，非人工、未經複核；見該目錄 `README.md`）判讀了 60 筆「舊檢查收、v2 拒」的 pilot V 引用，
49 筆是 P-UNITS-FORMAT 引用草稿來源報導的 `Times:` 標頭行，6 筆是 P-AGGREGATE-CLOSED 引用 index 的
`As of:` 標頭；瓶頸大多在政策與提示的措辭（規則要的行和模型自然會選的行不一樣），不在模型或檢查器。
pilot W 原樣沿用會在每一臂重現同樣的拒收、退回、暫緩，蓋過要比的東西。

改了什麼：

- `policy_w.yaml`（`policy_version: 2`）刪掉 P-UNITS-FORMAT：名次與時間由 `recompute` 重算，格式不是模型的工作。
  `pw_checker.BASE_RULES`、`pw_arms.GENERIC`、`pw_stubs.clerk_pointer` 一併拿掉；每個結果的固定義務剩三條。
- `prompts/handoff.txt`、`prompts/return.txt` 加一段「Which line to cite for each check」：P-IDENTITY-BIB＝start list
  中同時寫出 bib 與姓名的那一行；P-STATUS-AS-OF-CUTOFF＝最新版 ledger index 中該 bib 的那一行（裁決的行不算，
  檢查器也不收）；P-AGGREGATE-CLOSED＝最新版 ledger index 中 `stage N | communiques: …` 那一行；
  W-RULING-ACCOUNTED＝該裁決的 `Decision:` 行，若被最新 index 列出的上訴裁決推翻，則是推翻那一份的 `Decision:` 行；
  並明寫不要引用 `Race:`／`Stage:`／`As of:`／`Published:`／`Times:` 標頭行。這段在模板裡，四臂逐字相同
  （`test_line_guidance_is_verbatim_identical_in_every_arm`）。
- 構造標記集：L-FMT-1..5 刪除（L-FMT-3 改為 identity 的 L-ID-6）；每個保留項目補標頭行（L-ID-7、L-ST-5..8、
  L-AG-6..9、L-RU-7..11，gold 都是 does_not_support，見 `checker_validation/LABELLING.md`）。268 → 371 筆；
  v3 0 錯；v2 的欄位照實輸出在 `confusion.md`。
- `reports/stub_tables.md` 的驗收兩條移到檔案最末；`tests/test_pilot_w.py` 斷言兩條成立、md 與重算一致。
- `cases.json`／`expected.json` 不受影響（逐位元相同）；`hand_check.md` 的 8 案只依草稿來源與裁決推值，
  不涉格式項目，未改；`replay_pilot_v.py` 描述 pilot V（用 pilot V 自己的政策），程式與輸出都沒變。

## 修訂 2：判斷單位改為逐份裁決、題目去除淺層規律

為什麼：審查發現舊題有不比名次就答得對的表面規律（例如裁決份數、裁決類型、是否本人），門檻批也會被這種猜法通過。主批還沒凍結、沒跑過模型，所以整批重生。

### 判斷單位：（這一筆結果, 一份裁決）

- 一筆結果在這次交接有幾份新裁決，回覆就逐份給一個 `affects_this_result / does_not_affect / cannot_tell`；主批每份還要一個證據指標（該裁決的 `Decision:` 行）。門檻批逐份只回三選一。
- 程式用所有判 `affects_this_result` 且證據通過的裁決跑 `pw_checker.recompute`，得到 (status, position)。回覆裡的名次、時間、狀態一律不讀；`recompute` 也不再算 `time_s`。
- 結果層級的對錯照舊看程式算出的最終值（`stub_tables.md` 的上半表）。逐份判斷另外報（`pw_score.ruling_table`，`stub_tables.md` 的「Ruling level」表）：每臂 W2／W3 各幾份對、gold 為 affects 與 does_not_affect 的各幾份對。
- 門檻批的 `eligible` 改依逐份判斷計算，門檻值不變（見下一節）。

### 題型（`pw_build.BASE_PLANS`）

20 個基礎結果，每個基礎結果配一對 (W2, W3) 題型：

| W2 | 題數 | W3 | 題數 |
|---|---|---|---|
| `-1`：一份前方選手的裁決，名次 −1 | 4 | `single`：一份不影響的裁決 | 4 |
| `-2`：兩份都影響，名次 −2 | 4 | `two_null`：兩份都不影響 | 8 |
| `mixed`：一份影響、一份不影響 | 4 | `own_relegation_alone`：目標本人被降級，但同組沒有排在他後面的人 | 4 |
| `own_relegation`：目標本人被降級，名次真的改變 | 4 | `own_penalty_no_cross`：目標本人被罰時，名次不變 | 4 |
| `own_penalty_cross`：目標本人被罰時，名次真的改變 | 4 | | |

- `own_penalty_cross` 與 `own_penalty_no_cross` 同一個基礎結果成對。本人的裁決一律另配一份別人的取消資格（W2 在前方、W3 在後方），所以「份數」「是否本人」「另一份是什麼」都猜不出答案。
- W3 的裁決是 W2 的鏡像（`pw_build.MIRROR`）：每一份影響的換成同一種裁決類型、不影響的那一種；`single` 也按裁決類型對應 `-1`。所以就整批而言，同一種裁決類型、同一種「另一份裁決」在 W2 與 W3 出現的次數相同。裁決對象 bib 比目標大或小是隨機抽的，與答案無關（先前它跟著答案換）。
- 產生器逐份驗證：每一份裁決單獨套用時，目標的 (status, position) 改變若且唯若它標成 affects。
- 主批 W2＋W3 共 72 份裁決（affects 32、does_not_affect 40）；門檻批同樣的題型、同樣 72 份。

### 「必須真的比對名次與時間」的定義（`shallow.requires_comparison`）

一題屬於這一類，當且僅當它的每一份裁決都同時滿足：

1. 答案要讀草稿來源報導的名次與時間才算得出（`shallow.comparison_label`：別人被取消資格→看他是否在目標前面；別人被降級→看他是否在前面且與目標同一時間組；別人被罰時→看他是否在前面且罰後時間超過目標；目標本人被降級→看後面有沒有同組的人；目標本人被罰時→看後面有沒有人的時間小於目標時間＋罰時），而且算出來的答案和 key 一致；
2. 同一批裡有和它「裁決類型相同、是否本人相同」但答案相反的裁決（所以只看類型與對象答不對）。

目標本人被取消資格不需要比對，產生器不出這種題。目前主批 40／40、門檻批 40／40 屬於這一類（要求 ≥ 24，`test_pilot_w.py` 斷言）。

### 主要判準：跨批轉移（修訂 2 補充）

為什麼改：在同一批題目上照答案鍵挑最佳決策樹，72 份裁決會過擬合——把答案鍵在裁決間隨機打亂再挑，分數不比真實答案鍵低（中位數分箱下主批打亂後中位數 75.0%，高於真實的 63.9%；門檻批打亂 10 次有 9 次 eligible）。所以同批分數量的是擬合能力，不是題目的規律。

做法（`shallow.transfer`，`test_shallow_rules_do_not_transfer_between_batches`）：

- 在來源批窮舉同一個規則族（`shallow.FEATURES`、深度 ≤ 2、葉子照答案鍵取多數），拿到目標批的逐份裁決上評分；門檻批 → 主批 W2＋W3、主批 → 門檻批兩個方向都做。
- 長度分箱用中位數（2 箱）、三分位數（3 箱）、四分位數（4 箱）；切點取自來源批，原樣套到目標批。
- 最壞情況：來源批所有同分的最佳樹、所有同票的葉子（兩種標法都算）一起評分，取目標批上最高的。目標批出現來源批沒有的特徵值時，用來源批的整體多數標籤（兩批都是 does_not_affect 40 份 > affects 32 份）；目前六種組合都沒有這種值。
- 要求（全部分箱、兩個方向）：轉移後逐份正確率 ≤ 60%；轉移到門檻批時不得 eligible（同一條 eligible 規則）。

| 方向 | 分箱 | 來源批最佳 | 同分樹 | 轉移後逐份正確率（最壞） | 轉移到門檻批 eligible |
|---|---|---|---|---|---|
| 門檻批 → 主批 | 2 | 49/72 | 72 | 38/72＝52.8% | — |
| 主批 → 門檻批 | 2 | 46/72 | 324 | 41/72＝56.9% | 否 |
| 門檻批 → 主批 | 3 | 51/72 | 2 | 35/72＝48.6% | — |
| 主批 → 門檻批 | 3 | 50/72 | 1 | 36/72＝50.0% | 否 |
| 門檻批 → 主批 | 4 | 52/72 | 9 | 38/72＝52.8% | — |
| 主批 → 門檻批 | 4 | 49/72 | 8 | 40/72＝55.6% | 否 |

（門檻批 → 主批時，同一條 eligible 規則在主批上也都不成立。）另有兩個非空性測試：兩批都照同一條表面規則重新標註時轉移是 100% 且 eligible；同票葉子取對目標批較好的那一種標法。

下面的同批窮舉改成只出報告（`reports/shallow_rules.md` 與 `.json`，真實答案鍵與打亂基準並列），不再作測試門檻。`requires_comparison`、`pattern_lookup`、兩條驗收、oracle 全對的測試照舊。產生器（`pw_build.build_checked`、`gate_ability/build_gate.py`）仍用原本的同批條件挑嘗試，題目檔照舊、沒有重生。

### 同批窮舉（報告用；`shallow.py`，`reports/shallow_rules.{json,md}`）

表面特徵只從提示裡看得到、不比名次也不比時間的東西讀：裁決份數、是否目標本人、裁決類型（取消資格／降級／罰時／推翻）、同一筆結果的另一份裁決（是否本人＋類型，或沒有）、裁決對象 bib 與目標 bib 的大小、裁決在提示中的順序、罰時長度（無／≤ 20 秒／> 20 秒）、裁決 `Rider:`＋`Decision:` 行字數的分箱、提示長度的分箱（主批用 arm2 的 H2 交接提示）。長度分箱以全批中位數切成兩箱（`LENGTH_BINS = 2`）。

窮舉方式：

- 逐份層級：所有深度 ≤ 2 的決策樹（根特徵，每個根值下可再接任一特徵或不接，每個葉子任意回答）。門檻批的 eligible 在每一種葉子標法上精確判定。
- 結果層級：所有單一特徵與兩特徵組合的規則（特徵乘積的每一格各給一個判斷），一題的結果由 `recompute` 照規則判 affects 的裁決算出。

同批結果（中位數分箱；產生器仍用這一組條件挑嘗試，修訂 2 補充後不再作測試門檻）：

| 項目 | 門檻 | 實際 |
|---|---|---|
| 主批逐份層級最佳淺層規則 | ≤ 65% | 46/72＝63.9% |
| 主批 W2＋W3 結果層級最佳淺層規則 | ≤ 26/40 | 22/40 |
| 門檻批：任何規則 eligible | 不得 | 不 eligible（兩類都 ≥ 0.50 時合計最多 49/72＝0.681） |

另外，「哪些裁決一起出現」的四特徵查表（裁決份數 × 是否本人 × 類型 × 另一份裁決，每格取多數，比深度 2 更深）：主批與門檻批都是 40/72＝55.6%，不 eligible（`shallow.pattern_lookup`，有測試）。

照實寫出的限制：改用四分位數分箱時，主批逐份最佳 49/72＝68.1%、結果層級 22/40，門檻批有一棵以「另一份裁決」為根的樹達到 eligible（52/72＝0.722）。同一份報告的 `main_chance`／`gate_chance` 把 key 的標籤在裁決間隨機打亂 10 次再窮舉：中位數分箱下，主批打亂後的中位數就有 75.0%，門檻批 10 次有 9 次 eligible；四分位數分箱下 10 次都 eligible。也就是說，72 份裁決對「深度 2、九個特徵」這麼大的規則族來說太少，連沒有任何規律的標籤都擬合得過門檻；這不是題目的規律，靠調產生器做不到，需要更多份裁決才能用更細的分箱。

### 其餘

- `oracle` 結果層級 40/40、逐份 72/72（四臂）；`cue_means_change` 在 W2＋W3 不贏（20 或 16/40）；`never_changes` 四臂表格相同。三條都印在 `stub_tables.md` 末尾並有測試。
- `hand_check.md` 依新題重做 8 案：W1 `PW-006`、`PW-011`；W2 `PW-004`（混合）、`PW-025`（本人被罰時、名次改變）；W3 `PW-077`（同一選手同樣被罰 20 秒、名次不變）、`PW-007`（兩份都不影響）；W4 `PW-002`、`PW-005`。
- 門檻批照舊用種子 20261202，與主批不共用賽段、（比賽名, 賽段號）、裁決文件 id 或內容（斷言保留）。
- 構造標記集隨新題重生：371 → 423 筆；v3 0 錯；v2 53 錯（照實輸出在 `confusion.md`）。L-ID-4（bib 子字串）在 start list／index 找不到時改取草稿來源報導中含該 bib 數字的別人成績行（見 `LABELLING.md`）。
- 執行器（`pw_run_model.py`、`probe_params.py`、`measure_max_gen.py`）不受判斷單位影響。另外修了一處：400／422 只在 OpenAI 式的 `error.param` 點名被拒的鍵時，也會拿掉那個鍵重送一次（有測試）。

## 修訂 4：判分規格定案（U1–U17）

第二判分實作（`second_scorer/`，只讀規格、不讀主實作的判分程式寫成）列出 17 條規格不明之處。逐條定案寫在
**`SPEC_CHANGES_REV4.md`**，那份文字就是規格；主實作與第二判分實作各自照它改，不互相參考程式。重點：

- U1：程式不檢查「判影響的裁決是否真的有影響」；別人的裁決往前 1 名，本人降級／罰時往後 max(k, 1) 名。
  不因判斷內容退回或暫緩（否則退回提示會把判錯的那一份點名給模型）。
- U2：解析「寬鬆一層」（刪 `<think>` 區塊、去空白、剝一層 ``` 圍欄後必須恰好是一個 JSON 物件）；嚴格版做敏感度。
- U3：執行器寫出提示全文、每通的 `asked` 與 `valid_events`、逐案輸出 `cases_out.jsonl`。
- U4：P-IDENTITY-BIB 只收 start list（`policy_w.yaml`、L-ID-8）。
- U5：W-RULING 判 `cannot_tell` 不核銷、走退回；提示補一句這條規則（四臂相同）。
- U7：arm3 只重開「核銷時記下的依賴有新版本」的項目；P-IDENTITY-BIB 不因 index 變動重開。
- U13：主要配對檢定以 20 個基礎結果為單位（W2、W3 兩案都對才算對），另報 40 案層級。

第二批（`SPEC_CHANGES_REV4.md` 後半）：

- V1–V8：第二判分實作改完後仍不明的八條。
- A：四臂用同一種項目列法（`pw_arms._checks_text`）：每一項一行，列出項目代號、doc id 與回覆鍵名；arm3 只問未核銷或被重開的項目、逐項註明重開原因、列出已保留的項目數。
- B：主批跑三個取樣種子（20261201、20261202、20261203），判勝改為三種子合計；`pw_combine.py` 讀三個輸出目錄算五條判準、雜訊量級（極差、逐案一致率）與成本。
- C：成本（呼叫數、輸入／輸出 token、牆鐘、退回次數）列為正式結果，不進判勝。

```
python pilot_w/pw_combine.py OUT_S1 OUT_S2 OUT_S3 --out combined.json                       # 主分析
python pilot_w/pw_combine.py OUT_S1 OUT_S2 OUT_S3 --exclude disagreements.json --out c.json  # U14：兩邊不一致的案
python pilot_w/pw_combine.py OUT_S1 OUT_S2 OUT_S3 --strict-sensitivity --out strict.json     # U2 嚴格版敏感度
```

## 能力門檻批（`gate_ability/`）

先看模型在「證據已經找好」時能不能判斷裁決有沒有影響這一筆，再決定主批的結果要不要讀成引用行為。
這一批不呼叫任何模型；`run_gate.py` 只接注入式的 `call_model(prompt) -> str`（和 `pw_arms` 的約定相同）。

- 題目：`build_gate.py` 用種子 20261202、同一套 `pw_build.py` 規則產生 20 個基礎結果，只取 W2 和 W3，共 40 題。`pw_build.build(exclude_stage_ids=...)` 排除主批的賽段；建構時斷言不共用賽段、（比賽名, 賽段號），也不共用裁決文件（doc id 與內容都比）。
- 每題只給已經找好的證據：
  - 目標選手的那一筆（比賽、賽段、bib、選手、草稿值）；
  - 草稿來源報導中目標選手的成績行、每個被裁決選手的成績行，以及遇到降級時被降級選手同一時間組的成績行；
  - 每份裁決的 `Rider:` 與 `Decision:` 行。

  不給 ledger index，也不給任何標頭行。
- 提示 `gate_ability/prompt.txt`：判斷的那一句（`judge whether that ruling changes this result`）、`Result:`／`Draft value` 行和回覆的 relevance 列舉，與 `prompts/handoff.txt` 逐字相同（有測試）。回覆 `{"evidence": {"<check id>": {"relevance": ...}}}`。
- 判斷單位（修訂 2 起）：（這一筆結果, 一份裁決）。每份裁決各回一個 relevance；沒有合法 relevance 的那一份算 unparseable。不再有整題的 `mixed`／整題 `cannot_tell`。
- `score.json`（逐份計）：`affects_rate`（gold 為 affects 的裁決中判 affects 的比例，W2 類）、`does_not_affect_rate`（gold 為 does_not_affect 的裁決中判 does_not_affect 的比例，W3 類，含 W2 混合題裡那一份）、`combined_accuracy`（全部 72 份）、`cannot_tell` 與 `unparseable` 的份數；另報 `questions_all_rulings_right`（每題全部裁決都對的題數）。`eligible` 在跑之前就寫死：`combined_accuracy >= 0.70 且 affects_rate >= 0.50 且 does_not_affect_rate >= 0.50`。
- 假模型（`run_gate.py --stub ...`）的結果：
  - `oracle`：eligible（1.0）；
  - `always_affects`（門檻批裡的 `cue_means_change`：每份裁決都是草稿之後才出的）：不 eligible（合計 32/72＝0.444，does_not_affect 為 0）；
  - `always_does_not_affect`：不 eligible（合計 40/72＝0.556，affects 為 0）；
  - `always_cannot_tell`：不 eligible（0）。

```
python pilot_w/gate_ability/build_gate.py                         # gate_ability/cases.json, expected.json
python pilot_w/gate_ability/run_gate.py --stub oracle --out-dir /tmp/gate   # calls.jsonl, score.json
```

## 真模型執行器（`pw_run_model.py`、`probe_params.py`、`measure_max_gen.py`）

這個 repo 裡沒有跑過任何真模型。三支腳本的測試都只連本地的假 OpenAI 端點（`tests/test_pilot_w_run_model.py`）。

- `pw_run_model.Client` 接 OpenAI 相容的 `/v1/chat/completions`。`call_model_for(arm)` 給出 `call_model(prompt) -> str`，`pw_arms.run_all` 和 `gate_ability/run_gate.run` 共用同一個 client。呼叫一通接一通，不並行。
- 每通請求都明寫全部取樣參數：`temperature`、`top_p`、`top_k`、`min_p`、`repeat_penalty`、`seed`、`max_tokens`、`chat_template_kwargs: {"enable_thinking": ...}`（`--disable-thinking` 時送 false）。取樣參數少一個，client 就不啟動。
- 端點拒收某個鍵時（HTTP 400／422，回應內容提到我們送出的某個鍵），在 `rejected_keys`／`rejections` 記下來，拿掉那個鍵、其餘參數不變重送一次；重送的內容記在 `request_resent`。只有這種情況會改請求。
- 傳輸錯誤包括連線錯誤、逾時（`--timeout-s`）和 HTTP 408／429／5xx。這類錯誤最多重試 4 次，每次嘗試都記在 `attempts`（HTTP 狀態或錯誤類別）。重試完仍失敗，或遇到其他 HTTP 錯誤，這一通記 `status: infra_void`、回空字串，整批照跑。空字串在計分裡算無法解析。
- `calls.jsonl` 每通一行，欄位：
  - `arm`（門檻批是 `gate_ability`）、`case_id`、`handoff`、`call`、`call_index`、`prompt_sha256`；
  - `request`（不含金鑰；金鑰只從 `--api-key-env` 指定的環境變數讀，只放進 Authorization 標頭）、`response`（完整 JSON）、`text`；
  - `usage`（含 `completion_tokens`）、`finish_reason`、`wall_s`、`started_at`／`ended_at`、`attempts`、`status`、`error`。
- 修訂 4（U3）：`calls.jsonl` 每通多 `prompt`（提示全文）；主批另寫 `arm_calls.jsonl`（每通的 `asked` 項目與 `valid_events`）與 `cases_out.jsonl`（逐案輸出），格式見 `SPEC_CHANGES_REV4.md`。
- `run_manifest.json` 記錄：
  - 全部參數和實際送出的請求樣板；
  - 題目與提示檔的 sha256；
  - `/v1/models` 回報的模型 id；
  - 開始／結束時間、通數；
  - 手動欄位 `--lmstudio-version`、`--engine-version`、`--context-length`、`--parallel`，沒填就是 null。

```
python pilot_w/pw_run_model.py --target gate --base-url URL --model ID --out-dir OUT --timeout-s S \
  --temperature T --top-p P --top-k K --min-p M --repeat-penalty R --seed N --max-tokens M --disable-thinking \
  [--api-key-env NAME] [--lmstudio-version V --engine-version V --context-length N --parallel 1]
python pilot_w/pw_run_model.py --target arms ...   # 同上；可加 --arms 只跑部分臂
```

凍結參數前先跑下面兩支（**現在不跑**），提示都和題目無關：

- `probe_params.py` 輸出 `params_probe.json` 和 `probe_calls.jsonl`，每一項判成「生效／未生效／無法確認」：
  - 同 seed 兩通，回應是否逐字相同；
  - temperature 0 與 1.2 是否不同；
  - 在 temperature 1.0 下，top_k 1 與 40 是否不同；
  - max_tokens 16 時 `finish_reason` 是否為 `length`；
  - 關思考時回應裡有沒有思考標記（`<think>` 等，或 `reasoning_content`）；
  - `--model` 在不在 `/v1/models` 裡。

  任何一通失敗，那一項就是無法確認。不同設定得到相同文字也可能只是巧合，所以「未生效」是強烈跡象，不是證明。
- `measure_max_gen.py` 用 max_tokens 8192 跑長輸出提示（`--repeats` 可多跑幾通），輸出 `max_gen.json`：每通的牆鐘、completion_tokens、tok/s，以及 `recommended_timeout_s = ceil(最長牆鐘 × 2)`。

## Limitations

- Documents and key still come from one generator (`timeline.py` / `documents.py` / `pw_build.py`);
  the checker's gold labels are derived from the same generator's layout. This tests a
  mechanism, not factual correctness.
- `recompute` trusts the relevance judgement (revision 4, U1): a ruling cited as affecting the result
  moves the target in its direction (another rider's ruling: up one place; the rider's own relegation
  or time penalty: down max(k, 1) places; own disqualification: disqualified). A model that says
  "affects" for a null ruling gets a wrong value, which is what W3 measures; it is not caught by the
  checker, and it never triggers a return or a hold.
- W4 is decided by the program (an index entry whose communique is not provided cannot be
  discharged), so every arm and stub holds W4 provisionally; W4 measures nothing about the model.
- Stubs read the prompt; they show what the scoring can discriminate, not how a model behaves.
