# 正式批預註冊草稿挑錯審查（2026-11-29）

審查對象：`decisions/prereg/PREREG_20261129_LOCAL_REPAIR_FORMAL_DRAFT.md`。本檔只寫審查結論；未修改草稿或任何既有檔。

總評：**現狀不可凍結、不可發射。** 草稿的方向（組層級配對、v2.1 主評分、不要把「沒量到」寫成「一樣」）是對的，但目前仍有多處不能機械執行、與現有 runner／教材程式不一致、以及會在看結果後留下選擇空間的規則。以下依嚴重度排序；每條給位置、問題、重要性與建議改法。

## 必須改

### M1. 教材續抓指令與 N=60–80 規則目前不能機械執行

- **位置**：草稿第二節第 1 項（line 36）、第四節（line 85）；`ops/redo/repair_materials/realrev_slow_fetch.py` 的參數與完成邏輯。
- **問題**：草稿只寫 `realrev_slow_fetch.py --sets 80`，但程式實際必填 `--out-dir` 與 `--seed`，且結果會受 `--exclude-titles`／`--exclude-from`、`--end`、`--days`、`--cache-dir`、`--min-interval`、`--deadline-s`／`STOP` 影響。草稿也沒有定義「截止時」是哪個時間點或哪個停止事件。更關鍵的是，fetcher 只有在已建組數等於 `--sets` 時才寫最終 manifest；若只完成 60–79 組，不會自動產生可供凍結的最終 manifest。
- **為什麼重要**：N 是凍結欄位。現在仍可在看到已抓教材的難易、效度或組成後，選擇何時停止、是否降目標、是否重跑或補抓；即使不看模型結果，也會讓教材選擇失去可稽核性。60–79 的規則在現有程式下甚至沒有明確的輸出物。
- **建議改法**：凍結前寫死完整指令序列與所有參數；定義截止時間／停止條件；寫明「若不足 80，如何用已完成組數產生最終 manifest」的固定 finalize 步驟（例如只能用截止時已完成組數重跑一次 finalize，不得再挑題）；定義組排序、效度失敗時是否可由後續組遞補、以及部分完成組如何處理。

### M2. 正式教材的組名形狀會讓洩漏檢查 v2 必然不通過

- **位置**：草稿第十節 (h)（line 210）、第九節第 9 項（line 195）；`realrev_slow_fetch.py` line 944 產生 `set_01` 這類數字組名；`ops/redo/analysis/prompt_answer_leak_check.py` line 32–35、180–187。
- **問題**：fetcher 產生的是 `set_01`、`set_02`；洩漏檢查只接受 `set_[A-Z]\d{2}`（如 `set_A01`）。因此正式批 cell 路徑會被 v2 掃描記為 `path_shape_errors`，gate (h) 依草稿必然不通過。`c0_fetch_tokens.py` 的 source-host 形狀檢查也只預期 `set-[a-z]\d{2}`。
- **為什麼重要**：這不是命名美觀問題，而是正式批的必要擋門與 E5 成本輸入程式都假設了另一種教材命名。若臨時改名或改程式卻沒有在凍結前重審，會破壞可追溯性。
- **建議改法**：在凍結前二選一並寫死：教材命名改成與檢查器相同的字母形狀，或把檢查器／成本程式推廣到正式命名規則。無論哪一種，都要加小型測試向量，並更新附錄程式 hash。

### M3. 兩台交叉分配與格內順序在現有 runner 中不是草稿所寫的機制

- **位置**：草稿第九節第 4–5 項（lines 190–191）；`ops/d2/run_expT.py` lines 240–254、2386–2391、2424–2428。
- **問題**：草稿說每組 r1/r2 依 hash 分到不同主機；現有 runner 的 provider queue 是「一整個 set 的所有 reps 都在同一 provider」(`for sid in prov["sets"] for rep in ...`)，沒有 rep 層級主機分配。草稿說格內順序用每格 hash 排序；現有程式用一個全域 `random.Random(seed)` 依 set 掃描順序連續 shuffle，結果依賴組清單與順序，不是每格獨立 hash。草稿也未說明如何把「排序 hash」對應到各臂、如何處理 c0 不在 arms 內、以及如何在排序後施加 L→R 依賴。
- **為什麼重要**：交叉分配是控制主機差異的核心設計；順序隨機化是防止時間／負載偏差的核心設計。目前正式批實際會跑成另一種分配，且不可由草稿重現。
- **建議改法**：修改 plan schema／runner 支援 `(set, rep)` 層級分配，或改草稿明說不交叉；無論如何，凍結前必須產生並封存完整分配表與順序表 hash。把 hash 輸入字串、編碼、排序鍵、依賴約束修正規則寫成可測 pseudocode，並附 2–3 個公開測試向量。

### M4. 分母規則自相矛盾，`infra_void` 與缺失格的計分方式沒有寫死

- **位置**：草稿第五節第 4 項（line 112）、第十一節（lines 218–220）；`run_expT.py` lines 2405–2410。
- **問題**：line 112 寫「全部指派**且非純基礎設施作廢**的格留在分母」，好像 pure infra 不在主分母；line 219 又寫主結論以「全部指派格」為準、另報排除 infra 版。兩句不能直接同時成立。line 220 只說非 infra 缺最終報告記 0，沒有說 pure infra 在「全部指派格」版本中記 0、視為缺測、還是整個 `(set, rep)` 成對剔除。c0 infra 會同臂全部 void，單臂 infra 則會只打擊某一臂，兩者偏差方向不同。現有 runner 對非 `InfraError` 的未捕捉例外只記 batch error 並繼續其他 cell，可能留下完全沒有 `cell.json` 的格；草稿沒有規定這種 harness defect 是否整批作廢。
- **為什麼重要**：這是分母與缺失資料的核心規則。若 infra/missing 可被解讀為 0、剔除或缺失，分析者可在看結果後選對 L 有利的一種。單臂 infra 記 0 還會把基礎設施故障當成治療失敗，可能系統性偏向某臂。
- **建議改法**：用一個表格寫死：c0-wide void、單臂 void、部分報告、無報告、harness exception 分別如何進 x_L/x_S/x_R；主分析到底是 all-assigned-as-zero、complete paired cells、或其他 estimand。兩版敏感性可保留，但主版本只能一個。所有 uncaught harness exception 應 fail-closed 停止或整批標 invalid，不能靠人後判斷。

### M5. 主檢定只有種子與次數，沒有可凍結的分析程式或完整隨機演算法

- **位置**：草稿第六節 lines 125–135；第〇節 line 14。
- **問題**：草稿只寫 bootstrap 2,000 次、permutation 10,000 次與兩個種子。沒有指定輸入檔／欄位、缺失值處理、RNG 型別與 stream、bootstrap 如何抽組、percentile 區間插值、permutation 符號翻轉如何產生、p 值是否加 observed/tie、Holm adjusted p 的具體計算式、以及 v2 敏感度是否用完全同一 resamples。第〇節要求分析程式 hash，但草稿沒有指明這支程式。
- **為什麼重要**：同樣種子在不同 RNG/迴圈實作下會給不同區間與 p；2,000／10,000 次 Monte Carlo 的邊界結果尤其可能因實作差異翻轉。沒有程式與測試向量，就不是可機械執行的預註冊。
- **建議改法**：凍結前建立單一 analysis entry point，輸入只讀正式 root 與凍結 manifest；把 pseudocode、RNG、tie/inclusive p、Holm 公式、缺失規則和輸出 schema 寫入草稿或分析程式規格，附小型固定輸入的 expected output hash。

### M6. 「L 有效」新增的 Holm-p 條件與決策方原規則不一致，且未標明是加嚴

- **位置**：草稿第六節 lines 128–132。
- **問題**：使用者給決策方原文是「區間下界 >0 且點估計 ≥ +0.2／組；Holm 一族兩個比較」。草稿另外要求 L−S 的 Holm 校正後 `p < 0.05`。這是第三個獨立條件，不只是 Holm 家族的說明。草稿沒有標明這是決策規則變更，也沒有說明為什麼要同時要求 bootstrap CI 與 permutation p。
- **為什麼重要**：新增條件會降低通過率。它可以是合法的加嚴，但必須是決策方事前明確批准的規則，而不是草稿作者無聲改寫；否則事後不能判斷該用哪一版決策規則。
- **建議改法**：二選一：移除 Holm-p 條件、回到原規則；或明寫「本正式批決策規則較原句加嚴，新增第三條 Holm-adjusted p<0.05」，並同步修正樣本數理由與所有結論句。

### M7. 固定「未定」句會把反向效果或小型正效果錯寫成「沒有量到差別」

- **位置**：草稿第六節 lines 133–134、第十二節 line 226。
- **問題**：只要三條件任一不通過，草稿都要求寫「沒有量到差別／未定」。但「L 顯著低於 S」「L 顯著高於 S 但低於 +0.2」「點估計為正但不確定」是三種不同結果，不能全部寫成沒有量到差別。固定句中的「資料仍和最多 {u}／組的效果相容」也過強：95% 區間上界不是效果不可能超過 u 的證明；當 u 為負時句子更會變成暗示反向效果。
- **為什麼重要**：這正是會把「沒量到」誤寫成「沒有效果／一樣」或反向淡化掉負面結果的措辭漏洞。
- **建議改法**：事前列完整 outcome taxonomy：顯著反向、顯著正但低於 Δ、正但未定、接近零但未達等價界、真正通過。各自給固定句。把「最多相容」改成「在此方法與信心水準下，區間上界為 u」。

### M8. 樣本數理由的 power 數字忽略 Holm 加嚴，且不評估最小有意義效果 +0.2

- **位置**：草稿第四節 lines 92–103。
- **問題**：草稿用 true effect +0.3 計算约 0.709 power，但第六節實際還要求 Holm-adjusted p。若 L−S 是族內較小 p 的最好情況，Holm 第一層閾值是 0.025；用同一個 normal approximation，power 約 0.606，不是 0.709。對最小有意義效果 +0.2，未校正近似 power 只有約 0.387；在 Holm 最好情況約 0.285。並且 run2c `run2c_sample_size.py` 用 scorer 預設 v2 計算 pilot 差異，正式主評分是 v2.1；草稿沒有揭露這個版本差。
- **為什麼重要**：N 的合理性是凍結決策的一部分。現在的 70% 數字會讓決策方高估正式批辨識最小效果的能力。
- **建議改法**：照實改成「以 v2 pilot 變異數、normal approximation、未建模離散／host／runtime 差異的粗略上限」；分別列 true effect +0.2/+0.3、是否計入 Holm 的近似 power。若決策方不能接受低 power，必須提高 N 上限或降低/重定義最小效果，而不是用較樂觀數字帶過。

### M9. v2.1 評分器實作不完全符合封閉規則，效度檢查也沒有真正跑 v2/v2.1

- **位置**：草稿第五節 line 111、第二節 line 43；`SCORER_V2_RULES_20261129.md` E2/E14；`ops/redo/repair_materials/scorer_v2.py` lines 109–145；`ops/redo/repair_materials/validity.py` lines 79–190、374–390。
- **問題**：E14 只接受 `N, (M)` 逗號形，E2 接受無逗號的 `and` 形；目前 v2.1 regex 同時接受混合形 `38, and (7)`。粗體移除只檢查 `**` 數量為偶數，像 `38** and **(7)` 這種未成對包住成分的字串也會被移除後接受，與「只接受完整粗體標記」不符。更重要的是，`validity.py` 的 synthetic controls 使用自己內嵌的舊 comparator，完全沒有 import/call `scorer_v2`；其 integer_pair 分支也不含 v2.1 E14。草稿把「評分器合成控制」列為教材效度檢查，但現有檢查不能證明正式主評分器按規則運作。
- **為什麼重要**：主指標完全由 scorer 決定。若規格與實作不同，凍結 hash 只是把錯誤實作釘死；若 validity 檢查的是另一支 comparator，效度證據與正式分析脱鉤。
- **建議改法**：修正 scorer 或修正規格，二者只能一個為準；加入 E14 邊界測試（`38, (7)`、`38, and (7)`、 malformed bold）。教材 validity 的合成控制必須呼叫凍結版 `compare_answer_v2(..., scorer_version="v2.1")`，v2 另列敏感度。

### M10. 判定器分辨力門檻與 E3 的「按類」規則不能機械計算

- **位置**：草稿第七節 lines 143–148、line 156。
- **問題**：第七節說「按主機分層，並列每格」，但判定門檻沒有說是 pooled 全批、每台分別都要過、還是任一一台過即可。錯行／正確行雖有定義，但沒有指定從哪個 artifact 的哪個欄位取 M1 flag 與 scorer verdict。E3 還寫「錯行沿用第六節 v2 定義」：本檔第六節是主檢定，不是 scorer；而第七節實際使用 v2.1。E3 的「任一類 M1 旗標內錯率」也沒有定義類別是否為 D1/D2/D3、重疊旗標如何計、D1 空白行在只取有填行時是否有分母。
- **為什麼重要**：判定器 gate 決定能不能解讀 L/R。若 pooled/per-host/per-cell 或 D 類重疊規則可在事後選擇，gate 就失去事前性。
- **建議改法**：寫成資料庫式規則：輸入行集合、join key、flag 欄位、verdict 欄位、blank/parse_error 處理、D1/D2/D3 重疊計數、每類分子分母、門檻的聚合層級。修正 cross-reference 為第七節 v2.1 或明確改用 v2。

### M11. E1/E2/E4 的 count 與行轉移符號沒有可執行定義

- **位置**：草稿第七節 lines 154–157、第八節 lines 176–181。
- **問題**：`full_report_success_count(L)` 等沒有指定是 cell 數、組內 0–2 加總、還是 ratio，也沒有指定 infra/missing 如何計。`C→W/D + B→W > B→C + W→C` 中的 C/W/D/B 未定義；run2c 描述程式把 W 設為 `wrong + wrong_incomplete`、parse_error 另列 P，但草稿沒有採用或凍結這個映射。最終行缺失、被刪、由 filled 變 blank、parse_error 之間如何歸類也不知道。
- **為什麼重要**：E1/E2/E4 是淘汰規則，不只是圖表。符號未定義就會需要人判斷，且 parse_error/blank 的歸類足以翻轉「修復多於損壞」。
- **建議改法**：把轉移矩陣狀態機寫死，例如 `C/WI/W/P/B/Missing`，明定哪些合併為 W/D；指定逐行輸入 artifact、c0/final 檔案、缺失編碼與聚合單位。E1/E2/E4 的數值欄位名稱應與分析輸出 schema 一致。

### M12. E5 新版口徑仍有成本規則再修訂、單位混用、準確腿不明與程式不可重用

- **位置**：草稿 E5 lines 163–169；`ops/redo/analysis/c0_fetch_tokens.py` lines 4–16、46–47、226–297。
- **問題**：(1) 附註第七節的新版 E5 是 `total_tokens(F)+c0_fetch_tokens <= total_tokens(L)`；正式草稿又改成「逐格成本比值、組內平均、bootstrap 上界 ≤1」。這不是逐字沿用附註，而是再次改變決策規則，必須明確標成決策方新裁決，不能寫成只是實作細節。(2) c0 page-fetch 成本排除 cache，而 F/L `used_tokens_total` 定義包含 cache；若 cache 非零，這會低估 F 加計的 c0 找頁成本，對 F 有利。(3) 準確腿只寫 F 整份全對數 ≥ L，沒有說是全批 cell count、組層加總、比例，還是配對差；也沒有任何不確定性或非劣效界。(4) 現有 `c0_fetch_tokens.py` 的成本腿摘要採「所有 comparable cells 都滿足」規則，與草稿的組層平均比值 bootstrap 不同，且硬編碼 run2c materials/root 名稱，不是正式批通用程式；目前 pi `usage_from_log` 也只回傳 input/output，不保留 cache 欄位，代表 B_cap/E5 所稱 cache-inclusive total 是否真被量到還未證明。固定句「一開始就給片段不比局部修復差、也不比它貴」把 raw count 不較少直接寫成非劣效，過強。
- **為什麼重要**：E5 會影響「閉環是否必要」的機制結論。成本會計偏向 F、準確腿又只用描述性大小於等於，容易把噪音寫成產品結論；而未被明示的規則再修訂會讓人無法判斷正式批到底事前採用哪一版 E5。
- **建議改法**：先由決策方明確選擇附註版或正式草稿的 ratio/bootstrap 版；若採後者，標明這是 E5 的第二版修訂並給完整輸入/聚合公式。統一所有 token 成分；若 pi/LM Studio 不暴露 cache，應明寫兩邊實際都是 input+output，而不是公式含 cache。準確腿必須定義分母與統計/描述性判準。把成本程式泛化為正式批輸入，不再硬編碼 run2c；加入 numeric set id 測試。結論句降為事前定義的非劣效判斷，或改成「本批未見 F 較差」。

### M13. token 預算不是硬上限；牆鐘預算與 cache 計量也未事前寫清

- **位置**：草稿第一節 line 22、第九節 line 192；run2c plan `token_budget_note`；`run_expT.py` budget/token 檢查與 `ops/redo/redo.py::usage_from_log`。
- **問題**：研究問題說「同樣的總 token 預算上限」，但實作只在回合邊界停止，最後一輪可大幅超支；run2c plan 明寫 formal 前 TODO 是 implement hard mid-round cutoff。草稿選擇沿用 round-boundary，卻沒有明說它取代該 TODO，也沒有定義 overshoot 在主要比較中的角色。 runner 另有 `budget_s`（預設也存在）會造成 `stop_budget`，草稿完全未提。pi 的 `usage_from_log` 目前只彙總 input/output，未保留 cache creation/read 欄位。
- **為什麼重要**：若不同臂在最後一輪的超支量不同，名義上同 cap 並不是同實際預算；牆鐘停止是另一個未登記處理條件。cache 欄位若存在但被 parser 丟掉，B_cap 也不是草稿定義的 token 數。
- **建議改法**：凍結前決定並寫死：實作 hard mid-round cutoff，或明確把「nominal round-boundary cap plus measured overshoot」作為設計並給預定敏感性。將 `budget_s`、agent timeout、cache usage parser 行為列入凍結計畫與程式 hash。

### M14. F′ 加入規則不是事前規則，仍有看結果後決策空間

- **位置**：草稿第三節 lines 69–79。
- **問題**：加入條件使用「接近」「介於中間」等未定義詞；「只當描述臂或不加」本身仍保留兩個選項；「介於中間 → 回決策方」是在看 F′ 描述批結果後再決策。準確與成本的聚合單位也未定義，且第一條與「接近 L」可能重疊，沒有優先順序。
- **為什麼重要**：F′ 是否加入會改變臂數、成本比較、冒煙與洩漏檢查範圍。若規則不機械，描述批結果本身會成為選擇正式設計的依據，形成分叉花園。
- **建議改法**：把 F′ 描述批的輸入欄位、聚合、門檻、重疊時優先順序寫死；每個結果只能唯一映射到「加入正式臂／只外部描述／不跑」。不允許「回決策方再選」，除非該分支本身就預先定義為不發射正式批。

### M15. 冒煙擋門自身不可機械執行，且洩漏掃描漏掉主對照 S/TB 與可能的 F′

- **位置**：草稿第十節 lines 201–212；`prompt_answer_leak_check.py` line 32。
- **問題**：洩漏檢查 `ARMS=("L","R","F")`，不掃 S/TB、c0/base prompt，也不掃 FP；但 S 是主比較對照，F′ 可能加入。若答案鍵因模板 bug 進入 S prompt，現有 gate 不會發現。KS-1 也只寫「須通過」；實作對動態行是逐行 sanitize、失敗行改成 withheld 並計數，草稿沒有規定 `withheld_total>0` 是冒煙失敗、cell 作廢，還是干預的一部分。gate (g) 要求 bytes 截尾與 context exhaustion 欄位，目前 runner/cell schema 沒有明確的 context-exhaustion 欄位；gate (e) 的「全空白與任一空白初稿比例」沒有定義分子分母；gate (d) 的「真的走完」沒有指定哪些 artifact/status；negative control 的確切測試指令也未列出。冒煙組要「已納入排除清單」，但草稿沒有規定先產生/保留哪些互斥冒煙組、再重建排除清單、再抓正式批的順序。
- **為什麼重要**：這些是發射前 gate，不是事後描述。欄位或覆蓋範圍不清楚會使 gate 可由人寬嚴不一地認定；漏掃 S 尤其會讓主對照被答案鍵污染而未被發現。
- **建議改法**：擴充洩漏掃描到所有 agent-facing prompts（至少 c0/S/L/R/F/FP 或明確證明某些 prompt 不可能含動態答案）並修 numeric set id；明定 KS-1 是整份 rendered prompt fail-closed 還是允許 withheld 替換及其上限；逐項列每個 gate 的 command、input artifact、欄位名、通過條件。先固定冒煙 manifest，再重建 exclusion，再啟動正式抓取。

### M16. 排除清單與教材效度檢查的可重現性不足

- **位置**：草稿第二節 lines 42–43；`realrev_formal_exclusions.py`；`validity.py`。
- **問題**：排除清單由私有目錄遞迴掃描生成。草稿只記 411 個標題、14 個 manifests、titles hash，沒有凍結 14 個來源 manifest 的 key/sha256，也沒有指定 required manifests；私有樹若少放一個來源，掃描可能靜默少收排除標題。效度檢查只列抽象項目，沒有指定程式版本、threshold、pass/fail 欄位；如上所述 synthetic controls 還不是 v2/v2.1 scorer。
- **為什麼重要**：排除規則是防止正式組與 pilot/smoke/既有教材重疊的核心。效度檢查決定哪些組進 N。兩者都必須在看正式教材後不能再調。
- **建議改法**：凍結 exclusion summary 的完整 value-free 內容（每個 source key、manifest sha256、sets/titles counts）與 required-manifest 清單；寫死零交集檢查程式。效度檢查需指定 entry point、輸入、schema、每項 threshold 與失敗即整組排除的規則。

## 建議改

### R1. R 臂「保留全部空白行」的措辭與實作語意不完全相同

- **位置**：草稿第三節 line 56；`expT_feedback.py::select_R_claims` lines 2035–2106。
- **問題**：實作保留的是「L 標到且為空白的行」，再從所有有填行補足同數，不是保留報告中的全部空白行。
- **重要性**：R 是判定器機制對照，送行集合差異會改變機制解釋。
- **建議改法**：改成「保留全部 L 標到的空白行」，或若要保留所有空白行就修改實作並處理送行數不可能相等的情形。

### R2. 「格式補齊」分類可執行但概念上過寬

- **位置**：草稿第八節 lines 176–179。
- **問題**：`parse_error` 可能含有寫在多餘文字中的正確/錯誤值，`wrong_incomplete` 也可能是實質缺漏而非表面格式；把它們全部稱為格式補齊會低估語義修復。反之 strict wrong 是較保守的「明確錯值」。
- **重要性**：這些描述會影響機制敘事。
- **建議改法**：改名為「scorer 狀態轉移：wrong_incomplete/parse_error 起點」與「strict wrong 起點」，或再用 `missing`、`mismatches`、parse failure reason 細分。

### R3. 洩漏檢查 v2 是表面字串檢查，不應被寫成完整洩漏證明

- **位置**：草稿第九節 line 195、第十節 line 210；`prompt_answer_leak_check.py` method。
- **問題**：檢查只比 canonical full answer substring；對 integer_pair 的個別 apps/goals 數字、改寫語序、語義洩漏不一定命中。Evidence snippet 內容又被模板遮罩，這是合理設計但代表檢查範圍有限。
- **重要性**：零命中是必要條件，不是無洩漏證明。
- **建議改法**：草稿明寫這是一種 fail-closed 的表面外洩檢查及其覆蓋範圍，不要用「答案鍵外洩檢查通過」暗示所有形式都排除。

### R4. 主機／runtime 再現欄位仍不完整

- **位置**：草稿第九節 lines 187–189、第十二節 line 230。
- **問題**：草稿已補上 quantization 與主要 load parameters，這是好的；但沒有凍結 LM Studio 應用版本/build、作業系統/GPU/driver、`maxTokens`、eval/physical batch 等 readback 值。已知 unix socket path 長度造成首次併發 smoke 失敗，也未變成正式 launch rule。
- **重要性**：這些不一定系統性偏臂，但會影響重現與 infra 故障率。
- **建議改法**：把 host alignment 中已收集的完整 readback 摘要納入凍結附錄；寫明 socket path 長度/ symlink workaround 與失敗時 fail-closed 規則。

### R5. 拿掉前 2 組敏感度分析需要 tie 與方向規則

- **位置**：草稿第六節 line 135。
- **問題**：「同方向貢獻最大前 2 組」在差值相同、觀察方向為負、或 L−S/L−R 分別計算時沒有唯一規則。
- **重要性**：敏感度分析雖不改主判定，也應可重現。
- **建議改法**：寫明按哪個差值、遞減/遞增、tie 用 set_id hash 或字典序、每個比較各自選組。

### R6. bootstrap 方法本身可用，但應承認離散小樣本限制

- **位置**：草稿第六節 line 126。
- **問題**：組內 count 差是 -2..2 的離散量，percentile bootstrap 在 N=60–80 可能有离散與覆蓋誤差；這不是不能做，而是不能當精確 95%。
- **重要性**：避免把區間寫得比實際更確定。
- **建議改法**：保留方法但加限制句；若要更穩，事前改為 exact/enumeration 或 studentized/cluster bootstrap，並同步更新分析程式。

## 可接受／已寫對的重點

1. **分析單位寫為組是正確的**：x_arm,g ∈ {0,1,2}、bootstrap/permutation 都以組重抽或符號翻轉，能保留同組兩份初稿與交叉配對結構；逐份只作描述是對的。
2. **v2.1 主、v2 敏感度事先指定是對的方向**：問題不在並列本身，而在 scorer 實作與 validity 尚未對齊（見 M9）。
3. **不沿用 run2c 的 c0_all_blank 排除是對的**：正式主分析不應因內容表現事後排除；但 infra/missing 規則仍需按 M4 補完。
4. **F 不是純無 c0 產品管線的限制寫得清楚**：第十二節第 4 項承認 F 使用同格 c0 出口頁池，這是必要的誠實限制。
5. **適用範圍已明顯收束**：頁型、模型、思考模式、上下文、量化、引擎版本與兩台主機限制大致齊備；只需補 R4 的細節。
6. **禁止語清單方向正確**：「一樣」「沒有效果」「接近顯著」等禁用語有必要；但真正要修的是 M7 的固定未定句，否則仍會用另一種方式造成同類誤導。

## 凍結前最低檢查清單

在決策方補齊凍結欄位前，至少應先完成：

1. 可重跑的材料 finalize/exclusion/validity pipeline 與完整 hash；
2. rep-level host crossover、arm-order 實作與凍結表；
3. 主分析程式（含 bootstrap/permutation/Holm/missing rules）與測試向量；
4. scorer v2.1 與 validity synthetic controls 修正；
5. token/wall-clock budget 與 E5 成本會計的統一定義；
6. infra_void 主分母規則；
7. F′ 唯一決策規則；
8. 覆蓋 S/TB/FP 且支援正式 set id 的 leak gate。
