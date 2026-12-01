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
| `checker_validation/` | `build_set.py` + `LABELLING.md` (gold labels by construction, never by calling a checker), `labelled_pointers.json`, `validate.py` -> `confusion.{md,json}` (supports_v3 and v2), `replay_pilot_v.py` -> `replay/` (pilot-V pointers accepted by gate 1 and rejected by v2, by reason and batch, plus a seeded 60-item sample for human labelling; does not read `pilot_v/expected.json`). |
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

為什麼：`checker_validation/human_labels/SUMMARY.md` 標了 60 筆「舊檢查收、v2 拒」的 pilot V 引用，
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
- 一題的判斷：
  - 任何一項沒有合法的 relevance，算 unparseable；
  - 任何一項是 cannot_tell，算 cannot_tell；
  - 各項一致，就是那個值；
  - 不一致，算 mixed。

  W2 判 `affects_this_result`、W3 判 `does_not_affect` 才算對。
- `score.json`：`w2_affects_rate`、`w3_does_not_affect_rate`、`combined_accuracy`，以及 `cannot_tell`、`unparseable`、`mixed` 的題數。`eligible` 在跑之前就寫死：`combined_accuracy >= 0.70 且 W2 >= 0.50 且 W3 >= 0.50`。
- 假模型（`run_gate.py --stub ...`）的結果：
  - `oracle`：eligible（1.0）；
  - `always_affects`（門檻批裡的 `cue_means_change`：每份裁決都是草稿之後才出的）：不 eligible（0.5，W3 為 0）；
  - `always_does_not_affect`：不 eligible（0.5，W2 為 0）；
  - `always_cannot_tell`：不 eligible（0）。

```
python pilot_w/gate_ability/build_gate.py                         # gate_ability/cases.json, expected.json
python pilot_w/gate_ability/run_gate.py --stub oracle --out-dir /tmp/gate   # calls.jsonl, score.json
```

## 真模型執行器（`pw_run_model.py`、`probe_params.py`、`measure_max_gen.py`）

這個 repo 裡沒有跑過任何真模型。三支腳本的測試都只連本地的假 OpenAI 端點（`tests/test_pilot_w_run_model.py`）。

- `pw_run_model.Client` 接 OpenAI 相容的 `/v1/chat/completions`。`call_model_for(arm)` 給出 `call_model(prompt) -> str`，`pw_arms.run_all` 和 `gate_ability/run_gate.run` 共用同一個 client。呼叫一通接一通，不並行。
- 每通請求都明寫全部取樣參數：`temperature`、`top_p`、`top_k`、`repeat_penalty`、`seed`、`max_tokens`、`chat_template_kwargs: {"enable_thinking": ...}`（`--disable-thinking` 時送 false）。取樣參數少一個，client 就不啟動。
- 端點拒收某個鍵時（HTTP 400／422，回應內容提到我們送出的某個鍵），在 `rejected_keys`／`rejections` 記下來，拿掉那個鍵、其餘參數不變重送一次；重送的內容記在 `request_resent`。只有這種情況會改請求。
- 傳輸錯誤包括連線錯誤、逾時（`--timeout-s`）和 HTTP 408／429／5xx。這類錯誤最多重試 4 次，每次嘗試都記在 `attempts`（HTTP 狀態或錯誤類別）。重試完仍失敗，或遇到其他 HTTP 錯誤，這一通記 `status: infra_void`、回空字串，整批照跑。空字串在計分裡算無法解析。
- `calls.jsonl` 每通一行，欄位：
  - `arm`（門檻批是 `gate_ability`）、`case_id`、`handoff`、`call`、`call_index`、`prompt_sha256`；
  - `request`（不含金鑰；金鑰只從 `--api-key-env` 指定的環境變數讀，只放進 Authorization 標頭）、`response`（完整 JSON）、`text`；
  - `usage`（含 `completion_tokens`）、`finish_reason`、`wall_s`、`started_at`／`ended_at`、`attempts`、`status`、`error`。
- `run_manifest.json` 記錄：
  - 全部參數和實際送出的請求樣板；
  - 題目與提示檔的 sha256；
  - `/v1/models` 回報的模型 id；
  - 開始／結束時間、通數；
  - 手動欄位 `--lmstudio-version`、`--engine-version`、`--context-length`、`--parallel`，沒填就是 null。

```
python pilot_w/pw_run_model.py --target gate --base-url URL --model ID --out-dir OUT --timeout-s S \
  --temperature T --top-p P --top-k K --repeat-penalty R --seed N --max-tokens M --disable-thinking \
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
- `recompute` trusts the relevance judgement: a ruling cited as affecting the result moves the
  target by the fixed rule in its docstring. A model that says "affects" for a null ruling gets a
  wrong value, which is what W3 measures; it is not caught by the checker.
- W4 is decided by the program (an index entry whose communique is not provided cannot be
  discharged), so every arm and stub holds W4 provisionally; W4 measures nothing about the model.
- Stubs read the prompt; they show what the scoring can discriminate, not how a model behaves.
