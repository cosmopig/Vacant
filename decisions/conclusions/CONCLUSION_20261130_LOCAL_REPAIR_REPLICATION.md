# 本地修復獨立複製批結論檔

> 文件狀態：**決策方 vacant-hope 2026-11-30 核可**。本文只列固定句原文、機械判定、描述表與洩漏檢查連結、凍結後說明與限制；**不作詮釋**。
>
> 依據：[`decisions/prereg/PREREG_20261130_LOCAL_REPAIR_REPLICATION_DRAFT.md`](../prereg/PREREG_20261130_LOCAL_REPAIR_REPLICATION_DRAFT.md)（凍結 2026-11-29T19:20Z）。依該預註冊第〇節第 4 條，固定句字面的「正式批」在本批輸出中指當次被分析的本獨立複製批；固定句文字不改。

## 固定句原文

> 在正式批 N=80 組、每組 2 份初稿下，L 對 S 的每組整份全對數差為 +0.49／組（95% 區間 [+0.35, +0.64]，Holm 校正後 p＝0.0002）；在此方法與信心水準下，區間上界為 +0.64／組。符合事前兩條通過規則：Holm 校正後 p<0.05，且點估計至少 +0.2／組；L 有效。

- `fixed_main_sentence_category=pass`（類別：`pass`）。

## 複製判讀與批次邊界

- 本批固定句類別是 `pass`；依預註冊「複製判讀」節原文，複製判讀固定報「**複製成立**」。
- 預註冊原文：「正式批與本批不合併、不取平均、不以其中一批補另一批；兩批各自判定、各自報告。」
- `independent_replication_authorized=false`。依本批預註冊第六節第 7 條，本批不再往下自動授權；是否再做任何後續批，由決策方另行決定。

## 機械判定

以下數字全部由 [`ops/redo/audit/repair_replication_20261130/results/formal_analysis.json`](../../ops/redo/audit/repair_replication_20261130/results/formal_analysis.json) 讀出，不手抄、不重算。

- `batch_invalid=false`；`harness_error_counts={}`；主評分版本 v2.1，v2 並列。
- 主版本比較分母：L−S 80 組、L−R 80 組；兩個比較剔除組數皆 0，剔除比例皆 0.0，`void_exclusion_high=false`。

| 比較 | 點估計（／組） | 95% bootstrap 區間 | Holm 校正後 p | 剔除組數 |
|---|---:|---:|---:|---:|
| L−S | 0.4875 | [0.35, 0.6375] | 0.00019998000199980003 | 0 |
| L−R | 0.325 | [0.175, 0.4875] | 0.00029997000299970003 | 0 |

### 判定器分辨力擋門

`gate.passed=true`；`detector_integrity_mismatch_cells=0`；`missing_flag_artifact_cells=0`。三條件的機械數字：

| 條件 | 數字 | 判定 |
|---|---|---|
| 有填錯行數 ≥20 | wrong rows=733 | 通過 |
| 有填錯行被標率 ≥50% | 714/733=0.9740791268758526 | 通過 |
| 錯行被標率 ≥ 正確行被標率的 2 倍 | 正確行被標 0/1947=0.0；整數交叉相乘條件 `wrong_flagged*correct_rows >= 2*correct_flagged*wrong_rows` | 通過 |

### E1–E5

| 規則 | 機械輸出 | 觸發／成立狀態 |
|---|---|---|
| E1 | `full_report_success_count_L=125`、`full_report_success_count_S=86` | `triggered=false` |
| E2 | 修復 `B→C=94`、`W→C=480`；損壞 `C→W/D=0`、`B→W=0` | `triggered=false` |
| E3 | 旗標內錯率：D1=1.0、D2=1.0、D3=1.0；`row_lock_restore_errors_L=0`、`row_lock_restore_errors_R=0` | `all_classes_below_30pct=false`、`row_lock_restore_fault=false` |
| E4 | `full_report_success_count_L=125`、`full_report_success_count_R=99`；`filled_wrong_repair_count_L=480`、`filled_wrong_repair_count_R=301` | `triggered=false` |
| E5 | 準確腿：F=146、L=125、`holds=true`；成本腿：`evaluable=false`、`upper_at_most_1=null`；`both_legs_hold=false` | 成本腿**不可評估**；原因見限制 |

## 描述表

- Markdown：[`ops/redo/audit/repair_replication_20261130/results/DESCRIPTIVE_TABLE.md`](../../ops/redo/audit/repair_replication_20261130/results/DESCRIPTIVE_TABLE.md)，sha256 `cc98ca3d062a0bee8c284a2c6b29b7ae8f40344cd115ae29b485b7db7c2edc9c`
- JSON：[`ops/redo/audit/repair_replication_20261130/results/descriptive_table.json`](../../ops/redo/audit/repair_replication_20261130/results/descriptive_table.json)，sha256 `d14e70b10e1276c744d9816b94cd815bf14dc98a812a9c8e83d67c9aa3e4d7e5`
- 產生腳本：[`ops/redo/audit/repair_replication_20261130/results/build_descriptive_table_replication.py`](../../ops/redo/audit/repair_replication_20261130/results/build_descriptive_table_replication.py)，sha256 `3b355f61445cdde58f29d5c42a7023843213422aa31e462c697567511ec891cc`

## 洩漏檢查摘要

不貼任何命中內容；兩份檢查輸出檔的政策欄位原文均為：`This file intentionally contains no answer values, article/item names, endpoint IP addresses, home/private absolute paths, or private directory names.`

- 檢查項：`c0/run` base prompts 加 TB(S)/L/R/F/FP `round_N` prompts；比對方法是 canonicalized answer value 是否為 canonicalized masked prompt text 的子字串；比對前遮罩 agent 現值與 evidence snippet 本文；相同 prompt bytes 先去重。pass/fail 用遮罩後命中，未遮罩 `raw_hits` 只是控制項。
- [`prompt_leak_check_replication_frozen.json`](../../ops/redo/audit/repair_replication_20261130/results/prompt_leak_check_replication_frozen.json)：16 個 run roots、495 rounds、655 個 prompt files、495 個 unique prompt artifacts、8,859 次比較；遮罩後 `hits=0`、`hit_prompt_artifacts=0`；控制項 `raw_hits=221`、`raw_hit_prompt_artifacts=37`；`structural_errors=0`、`material_errors=0`、`path_shape_errors=0`、`rounds_missing_prompt=0`、`unreadable_prompt_files=0`。結論欄位原文：頂層 `"pass": true`；`totals.pass=true`。
- [`prompt_leak_check_replication_resolve.json`](../../ops/redo/audit/repair_replication_20261130/results/prompt_leak_check_replication_resolve.json)：總計數與命中數同上；另記 16/16 roots 的 manifest resolution 都是 `status=resolved`、`resolved_dir=final`、`identical_manifest_matches=1`、`error=null`，recorded manifest sha256 均為 `8f24bcf9915a5cc353c022df96b814f701ae2c8b499830a9c8b125a0b8dd80be`。結論欄位原文：頂層 `"pass": true`；`totals.pass=true`。

## 事後描述性分析（非預註冊、不判定）

- [`ops/redo/audit/repair_replication_20261130/posthoc_review_load/`](../../ops/redo/audit/repair_replication_20261130/posthoc_review_load/)：把正式批「人只需要看哪些」規則 v1 原樣套用到本批；**事後描述性、非預註冊、不判定**。
- [`ops/redo/audit/repair_replication_20261130/posthoc_deterministic_extract/`](../../ops/redo/audit/repair_replication_20261130/posthoc_deterministic_extract/)：把確定性擷取規則 v1 原樣套用到本批樣本外資料；**事後描述性、非預註冊、不判定**。

## 限制

1. 教材＝Wikipedia 足球生涯表頁（realrev 複製批；窗 2026-07-23～2026-11-20），格式列固定為 `Apps`／`Goals`；本批不支持其他領域或通用產品宣告。
2. 模型＝`qwen/qwen3.5-9b`；ctx＝262144。執行端＝兩台主機（1003／1004），`llama.cpp cuda12-avx2@2.73.0`；主機只作分層描述，不比較主機。
3. N＝80：2026-11-30T04:00:00Z 截止時通過效度入口且完成 finalize 的組數；N、截止與分母規則依凍結預註冊。
4. 三則凍結後說明：
   - [`POST_FREEZE_NOTE_01_exclusion_count.md`](../../ops/redo/audit/repair_replication_20261130/POST_FREEZE_NOTE_01_exclusion_count.md)：凍結文本中的「原排除清單 413」是行數筆誤，實為 411；651 總數不變，因 651＝411＋正式批 80 組新增 240 標題，凍結文本不改。
   - [`POST_FREEZE_NOTE_02_exclusion_input.md`](../../ops/redo/audit/repair_replication_20261130/POST_FREEZE_NOTE_02_exclusion_input.md)：凍結教材處理程式寫死只接受正式批 411 清單 sha 前綴，不能直接吃 651 聯集；實際做法是凍結程式仍用 411 清單，另以獨立機械檢查在 finalize 前對效度通過組全部 cycle-0 標題做 651 全量比對。最後檢查輸出：80 組、240 次標題比對、命中 0。
   - [`POST_FREEZE_NOTE_03_gate_bc_runtime_config.md`](../../ops/redo/audit/repair_replication_20261130/POST_FREEZE_NOTE_03_gate_bc_runtime_config.md)：擋門 (b)/(c) 第一次因驅動路徑失敗，修正路徑後重跑通過；但重跑擋門組態與正式格實際組態在 **run 目錄**一項不一致，見下兩條。
5. 擋門 (b)/(c) 驗的組態與實際組態在 run 目錄一項不一致：正式格的 pi `--session-dir` 在 runner root 底下、即在私有區底下；擋門重跑用私有區外短目錄。依說明 03，決策方裁決不改判準、照正式批實際組態發射；兩批的實際執行組態相同。給下一份預註冊的備註是擋門 (b) 應以正式格實際組態執行。
6. [`visibility_realcfg.json`](../../ops/redo/audit/repair_replication_20261130/visibility_realcfg.json) 的實際組態可見範圍檢查結果：1003 看到 11 個目錄、1 個檔案；1004 看到 11 個目錄、1 個檔案；兩台鏈外目錄皆 0、自己格以外檔案皆 0；`pass: true`。正式批的回溯查核見 [`CONCLUSION_20261129_LOCAL_REPAIR_FORMAL_POSTHOC_NOTE_01_sandbox_rundir.md`](CONCLUSION_20261129_LOCAL_REPAIR_FORMAL_POSTHOC_NOTE_01_sandbox_rundir.md)（可見目錄 8、檔案 1）。兩者的目錄層數不同只因路徑形狀：正式批 run 目錄在私有區下第 7 層；複製批正式格的 root 多一層父目錄（`repairrepl_roots_20261130`），run 目錄在第 8 層；本批的可見範圍檢查用的是冒煙 root 形狀的路徑（第 10 層）。三種形狀的判定規則相同，結果都只看得到通往自己 run 目錄的那一串目錄與自己格的內容。
7. E5 成本腿不可評估：160 個可配對 cells 中 159 個成本可算、1 個成本缺失（原因欄位為 `no_source_host_fetch_tool_call`），描述表只把 79 個可算組的均值比值列為描述；凍結條文規定成本資料不完整時該腿報「不可評」、不得插補，因此 formal_analysis 未輸出成本腿點估計，也不據此判定。
8. E5 成本單位限制：`c0_fetch_tokens` 依凍結定義只計 session 中 input＋output、排除 cache；F／L 的 `used_tokens_total` 含 cache，兩者 cache 覆蓋範圍不同。
9. F 用 c0 找到的頁，只回答「頁面找到之後，一開始就給片段是否足夠」；它不是完整做法。
10. 1 格 c0 無抓頁工具呼叫的形狀已列入描述表；該節只記錄行數與工具行為類型，不含候選值、答案、實體名、頁名或路徑。
11. 本設計最多支持「在此教材、模型、偵測器、token 上限與評分器下，L 相對 S/R 是否達事前門檻」；不支持通用智能提升、不支持所有領域、不支持產品級宣告。

## 執行環境、封存與提交雜湊

- 執行環境讀回：兩台均為 model `qwen/qwen3.5-9b`、ctx `262144`、parallel `2`、engine `cuda12-avx2@2.73.0`；`model_readback.matches_formal_batch=true`、`mismatches=[]`。固定處理條件含 B_cap=1,600,000、`budget_s=1800`、`agent_timeout_s=600`。
- 分析程式：[`ops/redo/analysis/formal_analysis.py`](../../ops/redo/analysis/formal_analysis.py)，sha256 `a50aedce4d700cdf62e0ca8f943137affd1897240fb0a075cae35ef67f1c4dd3`。
- 分析輸出 JSON：[`ops/redo/audit/repair_replication_20261130/results/formal_analysis.json`](../../ops/redo/audit/repair_replication_20261130/results/formal_analysis.json)，sha256 `ca2471153b01621093ab25920ee3d20bdd01666327a8bd210d737f6103e92852`；generated_utc `2026-11-30T06:42:29Z`。
- 凍結紀錄：[`ops/redo/audit/repair_replication_20261130/freeze.json`](../../ops/redo/audit/repair_replication_20261130/freeze.json)，sha256 `ad854659f3d13d504e0d59063aade2ea473ced0bf22592050369a032de9b70e5`；`frozen_utc=2026-11-30T04:02:38Z`。其中預註冊文件 sha256 `a78f55d5c89bcf2c339f248a7acb1caf6234032ee18ca5c83f2a17a707ed28d8`，教材 manifest sha256 `8f24bcf9915a5cc353c022df96b814f701ae2c8b499830a9c8b125a0b8dd80be`。
- `git log -- ops/redo/audit/repair_replication_20261130/` 的提交雜湊（作者欄皆為 repo 設定的 `vacant-auto`；其中凍結後說明 03 與兩份事後描述性分析由交辦方手動提交，其餘由無人值守驅動自動提交）：
  - 預註冊與凍結前補救：`222ae6536`、`f3e5596ba`、`ac9d71904`
  - 凍結紀錄：`c2dfcd955`
  - 凍結後說明 03：`453576657`
  - 冒煙擋門輸入與判定：`593b26e9f`
  - 第 1–8 批計畫：`52981ad47`、`ad90aa9e0`、`228a4e8b3`、`13f897fd7`、`48f6e4809`、`75ef0d621`、`73b47a88b`、`2391bbf45`
  - 全批完成後一次評分：`da4d1874e`
  - 兩份事後描述性分析：`5d283db6d`、`b57cc52ef`
