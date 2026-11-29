# 執行者檢查清單：路由基線（三模型單跑＋兩階段離線批次升級）

- 狀態：**草稿、未凍結、未授權發射。** 對應 `decisions/prereg/PREREG_DRAFT_20261130_ROUTING_BASELINE.md`。
- 用法：逐項打勾；每一項的輸出檔路徑與 sha256 寫進發射紀錄（私有）。私密實值（主機名、IP、家目錄路徑、金鑰、條目名）只存在私有發射紀錄，不進本 repo。
- 下列指令中 `<...>` 是佔位，執行者依私有環境填入；`${D2_PRIVATE}` 是私有教材根目錄的環境變數。
- **標「伺服器讀回」的欄位只能由伺服器實際回傳值填寫，不得手填、估計或沿用舊紀錄。** 讀不到就寫「無法計算」與原因，並停止。

## 一、程式與評分器（發射前）

- [ ] 1. 指定測試全過：
  ```
  .venv/bin/python -m pytest tests/test_routing_baseline_analysis.py tests/test_routing_baseline_plan.py \
      tests/test_scorer_v2.py tests/test_formal_materials.py tests/test_formal_analysis.py -q
  ```
- [ ] 2. 記錄 sha256（寫入凍結欄位）：
  ```
  sha256sum ops/redo/repair_materials/scorer_v2.py ops/redo/review/SCORER_V2_RULES_20261129.md \
      ops/redo/analysis/routing_baseline_analysis.py ops/redo/routing_baseline_plan.py \
      ops/d2/run_expT.py ops/d2/expT_feedback.py ops/redo/analysis/formal_analysis.py
  ```
  評分器 v2.1 的 sha256 必須等於範本預註冊第五節第 1 點寫死的值；不等即停止。

## 二、教材（零重疊、N 凍結）

- [ ] 3. 冒煙組清單先產生並納入排除清單；重建排除摘要（既有 realrev／repairmat 全部教材＋範本正式批＋其冒煙組）：
  ```
  .venv/bin/python ops/redo/repair_materials/realrev_formal_exclusions.py --d2-private "${D2_PRIVATE}" \
      --out-dir "${D2_PRIVATE}/<routing_materials_dir>" --require-manifest <範本正式批 manifest>
  ```
  確認排除摘要的 `source_manifest_count` 包含範本正式批與其冒煙組；記錄 `excluded_titles_sha256`。
  ⚠ **發射前阻擋項**：`formal_materials.py` 的 `process_set` 寫死上一批排除清單的 sha256 前綴（`EXCLUDED_TITLES_SHA256_PREFIX = "d875d9b9"`，`ops/redo/repair_materials/formal_materials.py:31,265`），新排除清單會讓每組都被拒。本 PR 不改既有檔；需由決策方決定另立新的教材包裝程式（帶本批排除清單 sha256）或其他做法，凍結前解決。
- [ ] 4. 抓教材並 finalize（與範本同一支產生器）：
  ```
  .venv/bin/python ops/redo/repair_materials/formal_materials.py --fetch-root <fetch_root> \
      --materials-root "${D2_PRIVATE}/<routing_materials_dir>" --excluded-titles <excluded_titles.json> --all
  .venv/bin/python ops/redo/repair_materials/formal_materials.py ... --finalize --cutoff <UTC 截止時間>
  ```
- [ ] 5. N_actual ≥ 40；寫死 N（目標 60）。N_actual < 40 不發射。
- [ ] 6. 零重疊機械檢查：新 manifest 的條目 × 排除清單交集數＝0（只輸出交集數，不輸出條目名）。

## 三、伺服器讀回與鎖定（每台、每個模型各一次）

依序在每台主機：只載入一個模型 → 讀回 → 記錄 → 卸載。讀回欄位（全部「伺服器讀回」）：

| 欄位 | 來源 |
|---|---|
| `model_id` | 伺服器已載入模型清單 |
| `model_file_sha256` | 模型檔本身的 sha256 |
| `quantization` | 伺服器回傳的量化欄位 |
| `thinking` | 是否能關閉思考；關閉後實際回應不含思考段（以一次冒煙請求查核） |
| `loaded_context_length` | 伺服器回傳的已載入上下文長度 |
| `models_loaded_count` | 必須＝1 |
| `parallel` | 伺服器回傳的並行數 |
| 取樣欄位（`maxTokens`、`samplingParams`） | agentcfg models.json；三模型與範本正式批一致，不另改溫度 |
| VRAM 是否足夠 | 在共同上下文與 `parallel` 下能載入並完成第一個長上下文請求 |

- [ ] 7. 共同上下文：先試 262,144；27B 載不進時，三個模型兩台一起降到同一個能載入的值，重新讀回。27B 在任何共同值下都載不進：停止，交決策方裁決。
- [ ] 8. 兩台主機設定一致：每個模型兩台的 `model_id`、`model_file_sha256`、`quantization`、`thinking`、`loaded_context_length`、`parallel`、取樣欄位逐欄相等（比照 `ops/redo/audit/repair_pilot_plan_20261129/host_alignment_262k.json` 的寫法，排除端點欄位）。
- [ ] 9. 寫鎖定檔 `model_lock.json`（私有）：
  ```json
  {"context_length": <讀回值>, "parallel": <讀回值>,
   "models": {"m09": {"model_id": "...", "model_file_sha256": "...", "quantization": "...", "thinking": "...",
                      "hosts": {"1003": {"loaded_context_length": 0, "models_loaded_count": 1, "parallel": 0},
                                "1004": {"loaded_context_length": 0, "models_loaded_count": 1, "parallel": 0}}},
              "m12": {...}, "m27": {...}}}
  ```
  計畫產生器會檢查：三個模型齊全、兩台齊全、上下文全等、每台只載一個、並行數全等；任一不符拒絕產生。

## 四、產生計畫

- [ ] 10. 產生計畫（只寫檔、不呼叫模型）：
  ```
  .venv/bin/python ops/redo/routing_baseline_plan.py --materials-dir "${D2_PRIVATE}/<routing_materials_dir>/final" \
      --materials-dir-label '${D2_PRIVATE}/<routing_materials_dir>/final' \
      --n-frozen <N> --model-lock <model_lock.json> --out-dir <plans_out_dir>
  ```
  `--materials-dir-label` 必須是 runner 讀得到的教材路徑（`run_expT.py` 的 `load_materials_specs` 會展開環境變數後找 `manifest.json`，`ops/d2/run_expT.py:145-154`）；不給就留佔位、runner 會停止。重跑一次，兩次輸出逐位元相同（`sha256sum <plans_out_dir>/*`）。記錄 `index.json` sha256。
- [ ] 11. 補 agentcfg：每個模型一份 models.json，把計畫檔內 `<LOCK_AT_LAUNCH:agentcfg_dir:..>`、`models_json_sha256`、`alignment_report` 佔位換成實值後重算 sha256；**計畫檔內不得留任何 `<LOCK_AT_LAUNCH` 字串**（`grep -c LOCK_AT_LAUNCH <plans_out_dir>/*.json` 全為 0）。

## 五、冒煙（發射前；只看欄位，不看答對率）

- [ ] 12. sandbox negative control、netns selftest（比照範本第十節 (b)(c)）：
  ```
  .venv/bin/python ops/d2/sandbox_negctl.py --formal-shape --venv <venv> --d2-private "${D2_PRIVATE}" --label <label> --out <out>
  .venv/bin/python ops/d2/netns_selftest.py --models-json <models.json> --venv <venv> --out <out>
  ```
- [ ] 13. 每台最多 4 組冒煙、三個模型都跑，冒煙組不得進正式批。對每份冒煙初稿確認下列欄位**存在且可讀**（不要求為 0）：空白行數、逾時（`rc`）、上下文耗盡、結構檢查、parse_error 計數、截尾次數、輸入／輸出 token、輪數、模型／工具／總牆鐘（session 時間戳可解析）。
- [ ] 14. 冒煙時實測一次換模型：記錄 `unload_s`、`load_s`、`first_long_request_s` 三項都有值。
- [ ] 15. prompt answer leak check（c0 prompt）：
  ```
  .venv/bin/python ops/redo/analysis/prompt_answer_leak_check.py --root <smoke_root_spec> --out <out>
  ```
  遮罩後答案鍵命中數與結構異常數都＝0。

## 六、凍結

- [ ] 16. 填完預註冊第十三節所有欄位；確認主比較配對（草稿為 m09→m27）；決策方簽核；移除「草稿」狀態。凍結後不得改分析程式。

## 七、執行（每台各自依序，兩台可同時）

- [ ] 17. `m09`：只載 m09，讀回確認與鎖定檔相同，
  ```
  .venv/bin/python ops/d2/run_expT.py run --plan <plans_out_dir>/routebase_m09_<host>.json --root <runs>/routebase_m09_<host>
  ```
- [ ] 18. 換模型量測（m09→m12）：計時「卸載 m09」「載入 m12（共同上下文）」「第一個長上下文請求」，寫入 `switch_timing.json`：
  ```json
  {"switches": [{"host": "1003", "to_model": "m12", "unload_s": 0, "load_s": 0, "first_long_request_s": 0}]}
  ```
  再讀回一次確認 `models_loaded_count == 1`。
- [ ] 19. `m12`：同第 17 項（`routebase_m12_<host>`）。
- [ ] 20. 換模型量測（m12→m27）：同第 18 項，`to_model: "m27"`。
- [ ] 21. `m27`：同第 17 項（`routebase_m27_<host>`）。
- [ ] 22. 盲性：六個 root 全部完成前，不跑分析程式、不看 report.md、不彙總任何 verdict。只可看 runner.log 進度與完整性。

## 八、分析（全批完成後）

- [ ] 23. 確認分析程式 sha256 與凍結值相同，然後：
  ```
  .venv/bin/python ops/redo/analysis/routing_baseline_analysis.py --manifest <final/manifest.json> \
      --roots <runs>/routebase_m09_1003 <runs>/routebase_m09_1004 <runs>/routebase_m12_1003 \
              <runs>/routebase_m12_1004 <runs>/routebase_m27_1003 <runs>/routebase_m27_1004 \
      --switch-timing <switch_timing.json> --out <analysis.json>
  ```
  結束碼 2＝harness 錯誤，判「作廢（harness 錯誤）」，不得人工改判。
- [ ] 24. 輸出中算不出的數值保留 `null` 與「無法計算」說明，不得補值。

## 九、本次假設與依據

| # | 假設 | 依據（檔名:行號） |
|---|---|---|
| A1 | 每組兩個 claim（Apps／Goals），教材由 `formal_materials.py` 的 `process_set` 產生 | `decisions/prereg/PREREG_20261129_LOCAL_REPAIR_FORMAL_DRAFT.md:17-18` |
| A2 | 奇數完成序號 → 1003、偶數 → 1004；序號來自 `finalize.json` | 同上 `:27`；`ops/redo/repair_materials/make_wave_plans.py:21,35-45` |
| A3 | 同組全部格同台 | 同上預註冊 `:30` |
| A4 | 臂 A＝單輪、無偵測回饋、無修復回合；runner 記 `stop_reason="native_c0"` | 同上預註冊 `:35`；`ops/d2/run_expT.py:1337-1343` |
| A5 | 整份全對＝全部 claim 為 `correct`；主指標 `x∈{0,1,2}` | 同上預註冊 `:47-48`；`ops/redo/analysis/formal_analysis.py:263-299` |
| A6 | bootstrap 2,000 次 seed 20261129、置換 10,000 次 seed 20261130、加一校正，直接匯入範本函式 | 同上預註冊 `:66,68`；`formal_analysis.py:152-231` |
| A7 | 作廢格不補 0；c0 作廢整組共同剔除；harness 例外 fail-closed；剔除 >10% 加註 | 同上預註冊 `:49-58` |
| A8 | 評分器 v2.1 主、v2 並列 | 同上預註冊 `:46,78` |
| A9 | 逾時以 `rc == "timeout"` 判定；`wall_s` 為該次 agent 執行牆鐘 | `ops/d2/run_expT.py:667,674,681` |
| A10 | 上下文耗盡＝session 行含 `Context size has been exceeded`；截尾＝`toolResult.details.truncation.truncatedBy == "bytes"` | `ops/redo/analysis/pilot1_q1.py:34,120-150` |
| A11 | 結構檢查用 `check_claim_structure`（不看答案） | `ops/d2/expT_feedback.py:1757-1763` |
| A12 | 取樣與思考設定沿用範本 agentcfg（`maxTokens` 8192、`reasoning_effort` none 為 qwen3.5-9b 的既有讀回值；12B／27B 必須另行讀回） | `ops/redo/audit/repair_pilot_plan_20261129/host_alignment_262k.json:90-100` |
| A13 | 計畫範本、provider 名稱、`agent_timeout_s=600`、`budget_s=1800`、`parallel=2` 取自 run2c 計畫檔（`parallel` 本批改為讀回鎖定） | `ops/d2/plans/repair_pilot_run2c_qwen9b.json:18-19,60-70` |
| A14 | 冒煙每台最多 4 組、只看欄位；(b)(c)(g)(h) 檢查沿用 | 同上預註冊 `:140-150` |
| A15 | 排除清單由 `iter_source_manifest_paths` 掃既有 realrev／repairmat manifest | `ops/redo/repair_materials/realrev_formal_exclusions.py:93-123` |
| A16 | 主比較配對為 m09→m27（交辦未指明配對；草稿假設） | 交辦內容「先讓較小的本機模型做…改交較大的模型」；無檔案依據，待決策方確認 |
| A17 | 模型時間／工具時間由 session 時間戳相減；runner 本身不記這兩項 | `ops/d2/run_expT.py:674-681` 只記總 `wall_s`；本程式 `session_stats` 自行計算 |
| A18 | 兩階段牆鐘的 S 只在「該台有任一升級份」時加一次；`parallel>1` 時 `wall_s` 是每份的牆鐘，不是批次經過時間 | 本草稿設計；`run_expT.py:674` |
| A20 | 逾時且沒有任何成功模型呼叫的格，runner 視為基礎設施失敗（`InfraError`→`infra_void`），本分析照作廢處理、不算 F_det 觸發；有成功呼叫的逾時才是 `rc == "timeout"` | `ops/d2/run_expT.py:665-690` |
| A19 | `parse_error` 觸發依交辦納入，但需要評分器（讀答案種類）；部署端是否能不讀答案鍵重現，本批只記錄、不判斷 | `ops/redo/review/SCORER_V2_RULES_20261129.md`（verdict 只有四種）；交辦內容 |

## 十、目前無法計算的項目

本清單撰寫時沒有任何模型執行資料，以下全部**無法計算**（原因：尚未執行）：各模型失敗率、F_det 率、升級率、條件機率、假放行率、兩階段期望整份全對數與牆鐘、牆鐘比、e*、換模型時間 S、27B 能否在 24 GB 單卡與 262,144 上下文下載入、12B／27B 能否關閉思考。
