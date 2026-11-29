# 局部修復實驗準備一頁說明（REPAIR_PILOT_PREP，2026-11-29）

> 分支：`agy/repair-pilot-prep`（基於 `origin/auto/redo` `dcc4e1881`）。僅寫預註冊草稿、最小 harness 改動與假 agent 單元測試；**未發射任何實驗、未呼叫任何模型或 API、未改動既有臂行為**。

---

## 一、改了什麼（`file:line`）

- **`decisions/prereg/PREREG_DRAFT_20261129_LOCAL_REPAIR.md:1-263`**（新增，標 `DRAFT`）：
  - 單一問題、五臂設計（A 初稿不動／S＝原 TB 只退空白／L 鎖行局部修復／R 分層隨機同數局部修復／F 首輪即給同片段與欄位規格）、固定字元窗（±250 字元）證據片段規則、無答案判定器（`D1 ∨ D2 ∨ D3` 保守預設＋M2 同機判別選項，並正面拆出 5× 一致度與外部判別器之等預算衝突）、主指標（整份全部必填行都對比例）與四分修復／損壞帳、等預算 `B_cap` 定義、單一主比較（L 對 S，Δ=10pp，固定四句主句與禁用句）及獨立機制對照家族（L 對 R、L 對 F、R 對 S）、依確認批次實測組間 SD（11.9–33.2pp）估算之 12／30／40／60 組檢定力表、發射前硬擋門（直引 `LAUNCH_CHECKS.md` 與 B24／B25／B37／B42／B44／B49／B51–B58／B60／B61）、新教材規格（三類 1:1:1、答案鍵清潔規則、無答案行處置）及誠實限制段（含 0.07–0.43 自修率天花板）。
- **`ops/d2/expT_feedback.py`**（僅擴充，不改動既有 `EXPT_ARMS` 與 `STATIC_TEMPLATES`）：
  - `:66-82`：新增 `LOCAL_REPAIR_ARMS = ("L", "R", "F")`、`ALL_EXPT_ARMS`、`PROBLEM_STRUCT_INVALID`、`DEFAULT_SNIPPET_WINDOW_CHARS = 250`。
  - `:1384`：`make_trigger_evidence` 的 `record_based` 納入 `"L"`。
  - `:1598-1655`：新增獨立 `LOCAL_REPAIR_TEMPLATES` 註冊表與模組載入時強制執行的 `verify_local_repair_templates_ks1`（同時過 `memory.assert_ks1_clean` 與 `feedback_ks1_clean`），保留原 `STATIC_TEMPLATES` 逐位不變。
  - `:1658-1875`：新增 `usage_total_tokens`（與 `expT_metrics._usage_tokens` 同口徑）、`DEFAULT_FIELD_SPECS`／`format_field_spec`、`check_claim_structure`（D2 結構檢查）與 `compute_local_repair_flags`（D1 空白 ∨ D2 結構 ∨ D3 B24 F1；不套 F3 以免模型用片段修好卻因未重抓被重複誤標）。
  - `:1878-2026`：新增 `enforce_row_lock`（將所有未標行逐字還原回輪前／初稿原值，並逐行記錄 `modified_value`／`modified_format`／`deleted` 與雜湊至 `row_lock.json`）。
  - `:2029-2100`：新增 `select_R_claims`（種子由 `sha256(f"{set_id}|r{rep}|round{round_idx}|{seed}|R")` 推出；預設分層保留空白行＋從全部有填行均勻無放回抽同數，保證 `len(R) == len(L)` 零不足額）。
  - `:2103-2433`：新增 `load_egress_plain_pages`、`extract_evidence_snippets`（標籤優先＋值次之、固定前後 `±W` 字元）、`render_local_repair_feedback`（L／R 共用）與 `render_F_first_round_prompt`（F 第 1 輪逐字同標籤片段＋欄位規格）。
- **`ops/d2/run_expT.py`**：
  - `:167-179`：`load_materials_specs` 選用透傳 `claim["field_spec"]`（無則與舊版相同）。
  - `:243-256`：`_order_arms_for_set_rep` 補上 `L` 在 `R` 之前（無 L／R 時洗牌順序逐位不變）。
  - `:280-291`：`ExpTRun.__init__` 接受 `ALL_EXPT_ARMS` 並讀取選用欄位 `token_budget`（預設 `None`）、`snippet_window_chars`、`field_specs`、`r_stratified`。
  - `:901-958`：`_do_set_rep` 分派 `L`/`R` 至 `_run_local_repair_cell`、`F` 至 `_run_first_round_evidence_cell`。
  - `:1324-1618`：`_run_arm_cell` 僅在 `token_budget is not None` 時啟用等預算回合截止與 `cell.json` 欄位；省略時既有臂逐位不變。
  - `:1653-2082`：`_run_local_repair_cell`（L／R 迴圈、每輪鎖行並存 `report_raw_agent.md` 與 `row_lock.json`、R 對齊 L 行數與輪數、等預算截止與簽章上鏈）。
  - `:2084-2263`：`_run_first_round_evidence_cell`（F 從乾淨 `template.md` 起跑、由 `c0` 出口頁池擷取同標籤片段、單輪完畢並記 token 帳與簽章上鏈）。
- **`tests/test_local_repair.py:1-544`**（新增）：7 個假 agent 與單元測試（KS-1 淨化與 WITHHELD、鎖行與越權還原記錄、R 雜湊種子與同數對齊、F 與 L 標籤片段逐字一致、5 臂端到端、token 上限截止、舊臂無 `token_budget` 逐位不變）。

---

## 二、跑了哪些測試與結果（全部單進程循序、`systemd-run MemoryMax=1500M`、零模型呼叫）

| 測試檔／指令 | 結果 | 驗證內容 |
|---|---|---|
| `pytest tests/test_local_repair.py -v` | **7/7 PASS** | 鎖行生效、越權改動還原並記錄、R/L 同行數與確定種子、F 首輪含同標籤片段、新模板 KS-1 與髒片段 WITHHELD、`token_budget` 截止、舊臂 schema 逐位不變 |
| `pytest tests/test_expT.py -v` | **12/12 PASS** | 既有 7 臂端到端、凍結計畫 `STATIC_TEMPLATES` 逐字相符、無家目錄／內網 IP |
| `ops/d2/expT_feedback.py check-ks1` | **23/23 PASS** | 原模板輸出逐字不變（新模板另於 import 時 10/10 PASS） |
| `ops/d2/expT_b36_spec_test.py --out /dev/null` | **20/20 ALL PASS** | B24 正規化規格不變性（含 B41 已知偏離標記） |
| `ops/d2/expT_b53_spec_test.py /dev/null` | **6/6 ALL PASS** | B53 越界兜底規則 |
| `ops/d2/expT_b54_test.py /dev/null` | **4/4 ALL PASS** | B54 出口對帳 |
| `ops/d2/expT_b55_spec_test.py …/expTc_b55_synthetic_cases.json /dev/null` | **51/51 ALL PASS** | B55/B56/B57/B58 越界機械訊號與啟發式測試 |
| `ops/d2/expT_b61_test.py /dev/null` | **5/5 ALL PASS** | B61 基礎設施與模型行為界線 |
| `ops/d2/expT_ctx_test.py /dev/null` | **5/5 ALL PASS** | 上下文用完分類 |
| `pytest tests/test_d2_{analysis,audit_verify,report,claude_agent}.py -q`（逐檔跑） | **8 + 9 + 5 + 8 PASS** | D2 分析、稽核、報告、Claude agent 既有回歸全過 |

---

## 三、還缺什麼才能發射

1. **新教材與清潔管線（目前 0 組）**：須新建抓取／抽取規則，以 `--exclude-from` 排除先前全部 `realrev*` 條目，在 DOM 層剔除相對年齡、註腳與指數成分，並選出**第三類結構不同頁面**（太空任務／天體或基礎設施二選一），建立 12 組 pilot（4:4:4）與互斥的正式題池（建議 40–60 組，1:1:1）。
2. **新欄位規格評分器與雙向審查（`LAUNCH_CHECKS.md` §1）**：須將 `field_spec_draft.md` 擴至第三類並寫成凍結的結構化評分器（檢查實體、關係、單位、尺度、幣別、期間、精度、必要集合），過雙向合成控制，並於 12 組 pilot 輸出上逐類人工抽核 40 行（誤判率 > 5% 欄位禁用）。
3. **兩處發射前程式補件**：
   - `run_expT.py` 單輪中硬切 token 上限（目前僅回合邊界截止＋記超支）；
   - `expTc_prelaunch.py` 擴充機械比對兩台 `models.json`／LM Studio 參數一致（封堵 B60）與新建局部修復分析腳本（含四分修復／損壞帳與第二家族 Holm）。
4. **誰審與拍板**：
   - **決策方（vacant-hope）**：拍板 (a) 判定器採 M1（純機械 0 token）或 M2（加同機 9B 單行判別，須先過獨立校準），或另開 5× 一致度家族；(b) 第三類頁面選型與正式組數（40 vs 60 組）；(c) pilot 後的固定 `B_cap` 常數。
   - **獨立方法學審查方（vacant-cloud）**：審查本預註冊草稿、新評分器雙向審查包、分析碼凍結 sha256 及發射前 B37／B51–B58／B60／B61 檢查輸出。

---

## 四、沒把握的地方（照實列）

1. **單純機械判定器（M1）的召回天花板**：為嚴格遵守單份 `A + S` 等預算，主設計保守移除了 5 份一致度（需 5× 算力）與外部雲端判別器（他模型）；只用 `D1 ∨ D2 ∨ D3` 在公司類頁面抓不到「值存在於頁面上但抄錯鄰欄（`R-他處`）」且 B24 在公司組 AUC 僅 0.53。這可能讓 L 在公司／第三類頁面召回偏低；反之若啟用 M2，9B 當自己判別器的校準與精確度未經實測，且會分走修復輪 token 預算。
2. **單輪內 token 超支（overshoot）**：現行最小 harness 改動在回合邊界截止並記錄 `token_budget_overshoot`；真實 `pi -p` 單輪可能做多次工具呼叫，若不補上即時 log／代理層硬切，最後一輪可能超過 `B_cap` 數十萬 token，造成預算不齊。
3. **F 臂與 `c0` 頁池的耦合**：為避免把「免找頁成本」混入「輸入表示效果」（同確認批次 C10 HP 教訓），F 臂從 `c0` 出口頁池抽標籤片段，但這在實務部署上不存在「先跑 `c0` 再跑 F」；若 `c0` 漏抓頁面，F 也拿不到該頁片段。此外，L／R 在有填行上可能比 F 多一段「值定位片段」，對齊並不完全逐字對稱（已於預註冊要求分開計數揭露）。
4. **中文／多表頁面與第三類題組的標籤定位命中率**：`extract_evidence_snippets` 的標籤定位規則是以確認批次足球／公司英文標籤測試的；若第三類新頁面的標籤重複出現在內文敘述而非資訊盒（首命中偏向導言），可能抓錯段落——須於 12 組 pilot 先量測片段命中目標值的比例再凍結。
5. **私有目錄確認**：`~/dev/ops/d2_private` 為不可列舉權限（711），本準備完全依據 repo 內已存檔稽核包（`ops/redo/audit/`）的公開無值數字計算變異與檢定力，未直接核對私有目錄檔案計數。
