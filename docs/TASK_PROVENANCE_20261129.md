# 題目來源、版本與選題規則查證（2026-11-29）

查閱日期：2026-11-29。本文只記錄實際打開讀過的來源；查不到就寫查不到，不用推測補齊。行號以本分支 `devin/1764528295-task-provenance`（基準 `origin/auto/redo`）為準。

## 1. `polyglot_py`（34 題 Python）

### 官方來源查到的事實

- Aider 官方文章說，polyglot benchmark「based on Exercism coding exercises」，含 C++、Go、Java、JavaScript、Python、Rust，並且是 Exercism 六語言 697 題中「most difficult 225 exercises」。來源：https://aider.chat/2024/12/21/polyglot.html 。
- 上游題庫 repo 是 https://github.com/Aider-AI/polyglot-benchmark 。README 說它是從 Exercism 各語言 track 抽出的 curated collection，並列出六個 Exercism track；內容 copyright © Exercism，依 Exercism 的 open source licenses 使用。
- 我實際 clone 該 repo 於 commit `7e0611e77b54e2dea774cdc0aa00cf9f7ed6144f`：六語言題數是 Python 34、JavaScript 49、Java 47、Go 39、Rust 30、C++ 26，合計 225。Python 34 個 slug 逐項是 `affine-cipher`、`beer-song`、`book-store`、`bottle-song`、`bowling`、`connect`、`dominoes`、`dot-dsl`、`food-chain`、`forth`、`go-counting`、`grade-school`、`grep`、`hangman`、`list-ops`、`paasio`、`phone-number`、`pig-latin`、`poker`、`pov`、`proverb`、`react`、`rest-api`、`robot-name`、`scale-generator`、`sgf-parsing`、`simple-linked-list`、`transpose`、`tree-building`、`two-bucket`、`variable-length-quantity`、`wordy`、`zebra-puzzle`、`zipper`。
- 這 34 個 slug 與 repo 內 `exercism_py_hard.json` 記錄的 polyglot 排除清單 34 項完全一致（`ops/redo/banks/exercism_py_hard.json:11-49`）。因此，`polyglot_py` 是 Aider polyglot benchmark 的 Python 子集這一點可以成立。
- 授權要分兩層說：`Aider-AI/polyglot-benchmark` repo 根目錄沒有 LICENSE 檔；每題目錄內有 Exercism 的 MIT License 文本。Exercism Python 與 JavaScript track 在 pinned commit 的 `LICENSE` 都是 MIT License（我讀到的檔案開頭均為 “MIT License / Copyright (c) 2021 Exercism”）。不能簡寫成「Aider polyglot benchmark 整個 repo 是 MIT」；較準確的說法是「內容源自 Exercism；Exercism Python／JavaScript track 為 MIT，Aider 彙整 repo 本身未附單一 LICENSE 檔」。

### repo 內的記載

- `decisions/DECISION_20260925_ZERO_CONFIG_EVAL.md:156-157` 寫「225 道 Exercism 練習題」；同檔 `:430` 釘到 `polyglot-benchmark @ 7e0611e77b54e2dea774cdc0aa00cf9f7ed6144f`，並註明「無 LICENSE 檔」。
- `ops/colab_campaign_20260927/scorers/polyglot_py.py:3-10` 直接稱它為「Aider Polyglot（Python 子集）」，並說判準出自 Aider `benchmark/benchmark.py::run_unit_tests`。
- `ops/eval/evidence_20260925/study_result.json:1249-1260` 記錄當時查到 225 題、六語言、逐語言測試的 deterministic grading；`:623-625` 更正「不能把 MIT 說成 Aider 彙整 repo 的授權」，因為 repo 無 LICENSE 檔。
- `ops/redo/banks/exercism_py_unused.json:11-50` 與 `ops/redo/banks/exercism_py_hard.json:11-50` 都把 `~/dev/ops/ref/bm_tasks/polyglot_py` 當成既有排除母體，逐項列出 34 個 slug。
- 但 repo 沒有記錄 `~/dev/ops/ref/bm_tasks/polyglot_py` 這個工作區格式最初是誰、用哪支程式、在哪個 commit 從 Aider 題庫轉出；`ops/redo/banks/BANK_NOTES.md:31-36` 只說後來的 Exercism 題庫「mirrors」它的格式，沒有說它的產生管線。結論：**repo 記載了上游與 pinned commit，但 polyglot_py 本地 bank 的實際取得／轉換過程未完整記載**。

### 查不到或互相矛盾的地方

- 查不到 `polyglot_py` 本地 bank 的建置腳本或首次匯入 commit。
- Aider 官方文章寫 225 題；pinned clone 的六語言分項相加也是 225（34+49+47+39+30+26）。我沒有發現這點矛盾。

## 2. Exercism Python／JavaScript track 的難度、測試產生與授權

### 官方來源查到的事實

- Exercism v3 maintainer 文件把 practice exercise 的 `difficulty` 定義為 0–10 的整數，用來描述題目難度，並說明未來是否保留此欄位「not clear」。來源：https://github.com/exercism/v3/blob/master/docs/maintainers/migrating-your-config-json-files.md 。
- difficulty 記在各語言 track 自己的 track-level `config.json`，不是 `problem-specifications` 的全域欄位。我讀了本 repo 釘的兩個版本：Python `config.json` at `479f11b44b02337b0413e805b948491c2179615a` 有 142 個 practice exercises，difficulty 值 1–9；JavaScript `config.json` at `70364d04ee58ae548fb2a14603d1dc1d46ddc8c1` 有 139 個 practice exercises，difficulty 值 1–9。
- JavaScript `CONTRIBUTING.md` 對新 exercise 明寫：在 `config.json` 建 entry、給 difficulty，「should be similar to similar exercises」。這是準則式描述，不是量表。來源：https://github.com/exercism/javascript/blob/main/CONTRIBUTING.md 。
- Python `CONTRIBUTING.md` 說 practice exercise 的描述與 instructions 來自 centralized `problem-specifications`；多數但非全部測試檔由 canonical data 機器產生。變更要先在 `problem-specifications` 提出並經 3 位 track maintainers 核准，再用 configlet 重新產生。若測試檔是自動產生，exercise 會有 `.meta/template.j2` 與 `.meta/tests.toml`；`<exercise_slug>_test.py` 由 Python Track Test Generator 產生。來源：https://github.com/exercism/python/blob/main/CONTRIBUTING.md 。
- JavaScript `CONTRIBUTING.md` 說 practice exercises 常有 canonical/shared data；`.meta/tests.toml` 用 UUID 記哪些 canonical tests 被實作，`configlet sync` 會把 `tests.toml` 與 canonical data 比對並互動更新，再同步 `<slug>.spec.js` 與 reference implementation。來源同上。
- `configlet` README 說 `sync` 會從 `problem-specifications` 更新 documentation、metadata、tests；若 exercise 有 canonical test data，必須有 `.meta/tests.toml`。來源：https://github.com/exercism/configlet 。
- Python 與 JavaScript track 的 LICENSE 均是 MIT License。

### repo 內的記載

- `ops/redo/banks/build_exercism_js.py:75-87` 直接讀 track 根目錄 `config.json` 的 `exercises.practice[].difficulty`；同檔 `:139-142` 在產生 rule 時寫「Filter to exercises with difficulty >= … in track config.json」。
- `ops/redo/banks/BANK_NOTES.md:99-107` 說 Python hard bank 使用 `exercism-python/config.json` 的 `exercises.practice[].difficulty`，不靠模型結果。
- `ops/redo/banks/exercism_py_hard.json:51-59` 的機械選題規則逐字包含「has difficulty >= 4 in track config.json (exercises.practice[].difficulty)」。

### 查不到或互相矛盾的地方

- 我沒有找到 Exercism 官方公開的、可機械套用的 difficulty 分級量表（例如什麼條件一定是 4 或 5）。JavaScript 文件只有「與相似題目相近」這種相對準則；Python 文件沒有更具體的分級規則。
- difficulty 是各 track 維護的 metadata，不能當成跨 track 完全同尺度的客觀難度。

## 3. unused40、hardpy26、hardjs34 的選題規則與時間線

### 官方來源查到的事實

這一題主要是 repo 內規則；外部事實只有 Exercism track 來源與 difficulty 欄位，見第 2 節。

### repo 內的記載

- **unused40**：`ops/redo/banks/exercism_py_unused.json:51-58` 逐字規則：候選是 `exercises/practice/*`、不是 34 個 `polyglot_py` slug、有必要檔；排除非 stdlib／外部網路或檔案 I/O；參考解要過 `unittest`、原始 stub 至少要失敗一個測試；再依 `sha256(slug + ':redo-unused-2026-11-20')` 升冪取前 40。`:59-67` 記錄 142→排除 polyglot 34→非 polyglot 108→驗證後 106→選 40。`ops/redo/banks/BANK_NOTES.md:5-11` 記錄來源 clone `https://github.com/exercism/python`、pinned commit `479f11b44b02337b0413e805b948491c2179615a`。
- unused40 計畫檔 `ops/redo/plans/unused40_vacantdo_rc1_pi_gemma12b_1004.json:153-156` 逐字寫「2026-11-20，第一通模型呼叫之前 commit」及「選題規則事先固定，見 ops/redo/banks/exercism_py_unused.json」。git log：bank manifest 與 builder 在 `5238e253f`（2026-11-20T07:57:01Z）入版；計畫檔在 `3fa89e847`（2026-11-20T08:01:33Z）入版。
- **hardpy26**：`ops/redo/banks/exercism_py_hard.json:51-59` 逐字規則：同 unused40 的候選、檔案、stdlib／I/O、參考解與 stub 驗證，另加 difficulty ≥4，最後依 `sha256(slug + ':redo-pyhard-2026-11-21')` 排序並取全部合格者。`:61-70` 記錄 142→排除 polyglot 34→非 polyglot 108→排除 difficulty <4 的 80→剩 28→排除 stub 已過的 2→選 26。
- hardpy26 計畫檔 `ops/redo/plans/hardpy26_vacantdo_rc3_pi_gemma12b_colab.json:138-141` 逐字寫「2026-11-21，第一通模型呼叫之前 commit」、原因「unused40 撞天花板…選題改用 exercism 的 difficulty ≥ 4」；`:154` 又寫「選題規則只用 exercism 自己的 difficulty 標籤（≥4）與事先寫死的 sha256 排序；從沒給任何模型跑過」。1004 版同文字在 `ops/redo/plans/hardpy26_vacantdo_rc3_pi_gemma12b_1004.json:136-152`。git log：bank 在 `960390dcda`（2026-11-21T00:48:03Z）入版；兩份計畫在 `5521703f26`（2026-11-21T00:50:28Z）入版。
- **hardjs34**：`ops/redo/banks/exercism_js_d4.json:30-41` 逐字規則：來源 `exercism/javascript` practice exercises，difficulty ≥4；必要檔 `.meta/config.json`、`.meta/proof.ci.js`、恰好一個 `*.spec.js`、恰好一個 solution stub、`.docs/instructions.md`；排除超出 root devDependencies 或需要網路者；啟用 Exercism CI marker；離線用 repo 的 babel/jest 與共用 `node_modules` 驗證 reference pass、starter stub fail；再依 `sha256(slug + ':redo-js-d4-2026-11-21')` 取前 34。同檔 `:35-41` 記錄 139→排除 difficulty <4 的 43→候選 96→排除 45→survivors 94→選 34；`:43-58` 給 difficulty 分布。
- hardjs34 rc4 計畫檔 `ops/redo/plans/hardjs34_vacantdo_rc4_pi_gemma12b_1003.json:148-151` 逐字寫「2026-11-21，第一通模型呼叫之前 commit」、題組為 `exercism/javascript 70364d04, difficulty ≥4`；`:164` 寫「選題規則只用 exercism 自己的 difficulty 標籤（≥4）與事先寫死的 sha256 排序；從沒給任何模型跑過」。git log：bank 在 `960390dcda`（2026-11-21T00:48:03Z）入版；rc3 計畫在 `5521703f26`（2026-11-21T00:50:28Z）入版；實際使用的 rc4 計畫在 `976e876a`（2026-11-21T02:12:20Z）重新註冊。

### 查不到或互相矛盾的地方

- 三組計畫檔都自我聲明「第一通模型呼叫之前 commit」，git log 也給出入版時間；但 repo 內沒有可獨立機械讀取的「第一通模型呼叫 timestamp」。報告生成時間只能作為批次完成後的上界：unused40 `2026-11-21T12:36:28Z`、hardpy26 Colab `2026-11-21T06:50:49Z`、hardjs34 `2026-11-23T05:56:43Z`（各 REPORT.json 的 `generated`）。因此可確認計畫入版早於報告產生，不能單靠 repo 精確證明「第一通」呼叫的時刻；原始 run root 不在 repo。

## 4. LiveCodeBench

### 官方來源查到的事實

- 官方 repo https://github.com/LiveCodeBench/LiveCodeBench 說 LiveCodeBench 持續從 LeetCode、AtCoder、CodeForces 三個競賽平台收集新題；用題目的發布日期降低訓練資料污染，評估時可選模型 cutoff 之後的題。
- 官方版本命名是 `release_v1` 到 `release_v6`：`release_v2` 是 2023-05 至 2024-05、511 題；`release_v3` 是 2023-05 至 2024-07、612 題。官方 README 也說可用 `--start_date`／`--end_date` 限定期間。

### repo 內的記載

- repo 的 `lcb_bank_v1/v2/v3` 是**本專案自製的 functional×medium/hard 子集標籤**，不能直接等同官方 `release_v1/v2/v3`。`ops/gain/build_lcb_bank.py:1-19` 寫明輸入是 HF `livecodebench/code_generation_lite` 原始 `test*.jsonl`，只收 functional（LeetCode、有 starter code）、只收 medium＋hard；`:77-117` 記錄剔除 stdin 型、非 medium/hard、混型、解析失敗與過大測資，hidden 最多 24 筆。
- `vacant_network/codebench.py:965-985` 寫明 v2＝v1 加 test4 視窗，120 題；v3＝test+test2+test3，189 題、與 v2 零交集、不是 v2 超集。`:1036-1048` 記錄實測日期：v2 是 2023-08-26 至 2025-04-05；v3 是 2023-05-07 至 2024-08-10。
- `ops/gain/data/lcb_bank_v2.jsonl` 實際 120 行，全部都是 LeetCode；`ops/gain/data/lcb_bank_v3.jsonl` 實際 189 行，也全部都是 LeetCode。這是因為 converter 只收有 `starter_code` 的 functional 題，不代表官方全集只有 LeetCode。
- `docs/BANKS_HOWTO.md:15-19` 把 `lcb2` 稱作「LiveCodeBench v2」、v3 稱作「LiveCodeBench v3」；這是容易誤讀的內部簡稱。git log：`lcb_bank_v2.jsonl` 在 `75cc4824`（2026-09-04T11:21:01+08:00）入版，commit 訊息寫「test4+5+6，120 題」；`lcb_bank_v3.jsonl` 在 `db8a7ddfa`（2026-09-04T18:33:47Z）入版，訊息寫「189 題新題…test/test2/test3」。

### 查不到或互相矛盾的地方

- repo 有 converter 與 commit 訊息，足以知道 120 題怎麼從原始 `test4+test5+test6` 過濾出來；但原始 `test*.jsonl` 不在 repo，`ops/gain/build_lcb_bank.py:3-4` 也明說「不進 repo，太大」。所以無法只從 repo 重新逐題驗證每個上游列。
- 內部 v2/v3 的日期範圍與官方 `release_v2/v3` 不一致：內部 v2 到 2025-04-05，官方 release_v2 只到 2024-05；內部 v3 到 2024-08-10，官方 release_v3 只到 2024-07。文件或論文中若寫「LiveCodeBench v2/v3」必須改成「repo 自製 lcb_bank_v2/v3（code_generation_lite 子集）」或另證明它對應官方某 release。

## 5. EvalPlus HumanEval+（v0.1.10）與 MBPP+（v0.2.0）

### 官方來源查到的事實

- Hugging Face `evalplus/humanevalplus` dataset card 記錄 `num_examples: 164`、license `apache-2.0`：`https://huggingface.co/datasets/evalplus/humanevalplus`。
- Hugging Face `evalplus/mbppplus` dataset card 記錄 `num_examples: 378`、license `apache-2.0`：`https://huggingface.co/datasets/evalplus/mbppplus`。
- EvalPlus v0.2.0 release notes 說 MBPP 原始約 1000 題，MBPP-sanitized 約 427 題；MBPP+ 先手工修整到 399 題，並把平均測試數從 3.1 增至 108.5。HumanEval+ 在該 release 從 v0.1.6 升到 v0.1.9，列出 test-case、prompt、contract fixes。來源：https://github.com/evalplus/evalplus/releases/tag/v0.2.0 。
- EvalPlus v0.3.1 release notes 說 HumanEval+ 維護到 v0.1.10、MBPP+ 維護到 v0.2.1；並說在 MBPP+ v0.2.0 中移除 broken tasks，399→378。來源：https://github.com/evalplus/evalplus/releases 。
- issue `#159`（我讀了 issue 與 comments）記錄 v0.2.0 移除 ill-formed tasks 的原則：solution 或 oracle 錯可以修，prompt 錯盡量不改而寧可移除；comment 明寫完成後 MBPP+ 由 399 減為 378。來源：https://github.com/evalplus/evalplus/issues/159 。

### repo 內的記載

- `vacant_network/codebench.py:329-341` 釘 MBPP+ v0.2.0 為 378 題、gzip jsonl SHA-256 `af43697e…`；loader fail-closed。
- `vacant_network/codebench.py:735-739` 釘 HumanEval+ v0.1.10 為 164 題、SHA-256 `272720b9…`；同檔 `:766-780` 說 loader 建構時驗題數、schema，並逐題編譯 `prompt + canonical_solution`。
- 實際實驗不是直接用滿官方題數：HumanEval+ 用 156/164。`ops/gain/gain_run.py:82-91` 逐題排除 8 題，理由包括 `random`、`eval()`、`hashlib` 不在 import 白名單或信封禁止、整數／表超過 128 MiB、`HumanEval/15` 時間餘裕不足；`docs/BANKS_HOWTO.md:73-90` 也逐題列出。
- MBPP+ 用 371/378，差 7 題。`docs/BANKS_HOWTO.md:92` 只說「差額同理由自己跑 `--gauge-scope bank` 會列出來」；`ops/gain/gain_run.py:54` 有 `GAIN_EVALPLUS_RESOURCE_EXCLUSIONS`（我未在此逐題抄錄），並在 `:180` 套用排除。也就是說，repo 的 371 是本專案沙箱量具排除後的分母，不是官方題數改變。

### 查不到或互相矛盾的地方

- 官方 release 的套件版本號、dataset 檔名版本號與資料內容版本容易混淆：repo 用的是 `MbppPlus-v0.2.0.jsonl.gz`（378 題）與 `HumanEvalPlus-v0.1.10.jsonl.gz`（164 題）；官方後來又說 MBPP+ maintenance 到 v0.2.1。本文沒有核對 v0.2.1 與 repo pinned v0.2.0 的差異，因為任務指定的是 v0.2.0。
- 官方有說明 399→378 是移除 broken/ill-formed tasks，issue 有原則與 commit 指示；我沒有在本文逐題列出 21 題名單。

## 6. DABstep

### 官方來源查到的事實

- 官方資料集是 Hugging Face `adyen/DABstep`：https://huggingface.co/datasets/adyen/DABstep 。dataset card YAML 標示 `license: cc-by-4.0`，tasks config 有 `all.jsonl` 與 `dev.jsonl`；LICENSE 文本為 Creative Commons Attribution 4.0 International。
- Hugging Face 官方部落格 https://huggingface.co/blog/dabstep 說 DABstep 由 Adyen 與 Hugging Face 建立，包含 450+ real-world data analysis tasks，並強調 factoid evaluation：輸出會映射到二元結果，對或錯，不靠解釋性評審。
- HF dataset viewer 顯示 tasks 460 rows，欄位含 `task_id`、`question`、`answer`、`guidelines`、`level`；`level` 有 easy／hard。
- 官方 baseline 細節在 repo 的評測計畫引用為 smolagents CodeAgent、最多 10 步、每次回答最多 3,000 token；這部分我沒有重新打開官方 baseline 程式核行號，本文只把它當 repo 內記載，不當成本次已核實的官方事實。

### repo 內的記載

- `decisions/DECISION_20260925_ZERO_CONFIG_EVAL.md:105-115` 記錄 DABstep 是 Adyen 付款資料分析題，資料有 7 個檔；450 題正式集、10 題 dev；官方評分是 scorer.py，數字允許誤差、字串模糊比對、不用 AI 評審。它同時警告：450 題正式集的答案是 Harbor 從公開排行榜抽出的「最短的被接受答案」，不是官方標準答案；只有 dev 10 題是真答案。
- 同檔 `:428` 釘 HF revision `51884d3339cbc1f05d0e2e02bac7995ea605d69a`，並記 dev 與正式集重疊 6 題、主集 79 題＝正式集 72 easy ∪ dev 7 hard。
- **77 題**：正式題組先選 79 題，見 `ops/eval/evidence_20260925/pilot/FORMAL_MANIFEST.json:17-45`（79 筆；69 筆 source 為 `harbor-450`、10 筆 source 為 `dev`）。預註冊 `decisions/prereg/PREREG_20260925_ZERO_CONFIG_DABSTEP.md:26-27` 釘這 79 題與每題 scorer；`:38-40` 再把主要分析改成 77 題，也就是去掉第 5、70 題；`:88-91` 記錄人類選擇「拿掉，主要分析用 77 題」。
- **100 題 hard 留出批**：`ops/eval/evidence_20260926_local/heldout/HELDOUT_MANIFEST.json:1-5` 的機械規則是 `random.Random(20260927).sample(sorted(450 Harbor DABstep tasks − formal 79 − {1716}), 100), sorted`，pool size 374、count 100，並逐題釘 `task_dir_sha256`。
- 後來 u274 的 274 題是再扣掉這 100 題：`ops/eval/local/make_unseen.py:1-8` 逐字說 450 題減正式 79、付費校準 1716、留出 100；`:48-55` 先驗證 100 題 hash，再產生 unseen manifest。`decisions/prereg/PREREG_20260927_NOCAP_UNSEEN.md:36` 稱 274 題全部是 hard。結論 `decisions/conclusions/CONCLUSION_20260928_NOCAP_UNSEEN_U274.md:13-15` 說時間上限內只跑完種子順序前 100 題，因此 README 所稱「u274 hard 100 題」其實是 u274 的前 100 個完成配對，不是另行選出的 100 題。

### 查不到或互相矛盾的地方

- repo 內「正式集 72 easy ∪ dev 7 hard＝79」與 manifest 的來源分布（69 筆 `harbor-450`＋10 筆 `dev`）需要在引用時小心：79 是不重複任務數，dev 10 中有 6 題與正式集重疊，不是 69+10 個獨立來源各算一次。
- `HELDOUT_MANIFEST` 的 pool size 是 374；這個數字由腳本對實際 Harbor 目錄計算而來。單看字面「450−79−1」會得到 370，不能直接這樣算，因為 dev／正式集與 Harbor 450 的 membership 有重疊。repo 沒有一小段人話把 374 的算術完全展開；這是文件中應標明的易混點。
- 我本次沒有核到官方評分程式逐行；「scorer.py 數字允許誤差、字串模糊比對」依 repo 記載轉述。

## 總結給論文附錄的措辭建議

1. `polyglot_py` 可寫成「Aider polyglot benchmark（pinned `7e0611e…`）的 Python 34 題子集，源自 Exercism Python track；本地 bank 的初次轉換管線未在 repo 記載」。
2. `lcb_bank_v2/v3` 不要無修飾寫成官方 `release_v2/v3`；寫成「從 HF `livecodebench/code_generation_lite` 的 test 視窗，用 repo 內 converter 取 functional×medium/hard 後固定的子集」。
3. HumanEval+／MBPP+ 的官方題數是 164／378；本專案實驗分母 156／371 是量具信封排除後，不是官方刪題。
4. DABstep 的 77 題是 79 題正式批去掉第 5、70 題；100 hard 是 274 unseen hard 中在時間上限內完成的前 100 個配對，而 274 本身由「450 Harbor 題 − 正式 79 − 校準 1716 − 留出 100」的機械規則產生。
