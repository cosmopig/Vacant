# 預註冊：方向 C 網頁擷取基線——本機 12B 重用正式批 78 組（2026-11-29）

- 狀態：**預註冊；本準備任務不得發射。** 發射只由交辦方執行。本文提交後視為凍結；更正只能附在檔尾並保留原文。
- 範圍：足球生涯表型維基頁面擷取；結論不外推到其他頁面或任務。
- 分析程式：`ops/redo/analysis/routing_baseline_analysis.py`（sha256 `a63fda8ee6a9c65d3e294aeaa8c9e5b786af79ecb237e948f5b631359a1b2d48`）。它匯入 `ops/redo/analysis/formal_analysis.py` 的重抽、置換、manifest 與評分函式；分析前必須核對後者 sha256 是 **`a50aedce4d700cdf62e0ca8f943137affd1897240fb0a075cae35ef67f1c4dd3`**，不符即停止，不得改用其他版本。

## 一、題組與重用偏差

1. 題組是**重用**正式批 78 組，不是新抽教材：`${D2_PRIVATE}/realrev_formal_20261129/materials_formal_v2/final/`；manifest 依 `final/manifest.json`，sha256 `599baf580ad15b21c32398b6536bca1e0049c3c0e8181459daffa50c4517b5ec`；`finalize.json` sha256 `5b8d902e9cf9353fb176a173cf1431f930e653c3b7673cc6b3c5c01df79f7ea1`。
2. 主機分配不重抽、不看內容，照正式批抓取完成序號：奇數 → 1003、偶數 → 1004。1003 為序號 1,3,...,77 的 39 組；1004 為序號 2,4,...,78 的 39 組。每組 2 份初稿 r1/r2。
3. 9B **不重跑**；直接使用正式批既有 c0（16 個 root：`${D2_PRIVATE}/repairformal_w01..w08_q9_{1003,1004}`）。
4. 已知偏差必須隨結論一起報告：正式批 9B 結果在設計本批時已知，因此題組重用不是獨立 holdout；模型選擇、上下文與分析問題是在看過 9B 結果後定下的，置換檢定只敘述這 78 組內的配對差，不能消除重用／選擇偏差。9B 與 12B 也不同時執行，時間、伺服器狀態與模型家族差異都與模型效果混在一起；主機 parity 只能控制題組分配，不能把這些差異變成隨機化。
5. 本批不重跑 9B、不改正式批教材、不重抓網頁；12B 讀的是同一批 revision-0 凍結頁。

## 二、12B 執行處理

1. 模型：LM Studio `gemma-4-12b-it-qat`；agentcfg 顯示名 `gemma-4-12b-nothink`；上下文 262,144；parallel/jobs 2；引擎為交辦方指定的 cuda12-avx2@2.73.0。發射前由發射者讀回伺服器狀態；本準備任務不呼叫端點、不把端點值寫入 repo。
2. 其餘執行設定同正式批：同一支 `ops/d2/run_expT.py`、同一個 prompt、同一種 `bwrap_netns` 沙箱、`agent_timeout_s=600`、`budget_s=1800`、B_cap `token_budget=1,600,000`、runner `MemoryMax=4G`、hook_no_gc、flag_matching `b24`、scorer v2.1（v2 只作敏感性並列）。
3. 只跑**單次原樣初稿**：計畫的臂清單是 `arms=["A"]`。這是 runner 支援的最小寫法：`run_expT.py` 在 282–285 行接受計畫給的臂清單；802–842 行先執行共享 c0 初稿；1337–1343 行對臂 A 只記 `native_c0`，不發回饋、不跑額外模型回合；904–982 行只對列出的臂分支。因為臂清單沒有 S/TB/L/R/F，那些修復或回饋臂不會跑。
4. 冒煙 root 只是功能擋門，永不進分析；正式 root 是 `cweb12b_q12_1003` 與 `cweb12b_q12_1004`。

## 三、量測、作廢與 F_det

1. 主指標：一份初稿「整份全對」＝該份 report.md 全部 claim 的 v2.1 verdict 都是 `correct`；每組兩份，故每模型每組 `x ∈ {0,1,2}`。v2 只並列報告，不進判讀。
2. 有效組：被比較兩個模型在同組 r1/r2 共 4 格都存在、非 `infra_void`、且有 `wall_s`。作廢或缺格不補 0、不插補；若超過 10% 組被排除，結論句末尾必須附分子分母。
3. F_det 照 `routing_baseline_analysis.py`：任一成立即觸發——(1) 空白或缺行；(2) `rc == "timeout"`；(3) session 含 `Context size has been exceeded`；(4) `expT_feedback.check_claim_structure` 對任一有填行回傳非空；(5) 任一行 v2.1 verdict 是 `parse_error`。
4. `parse_error` 由評分器判定，評分器會讀答案鍵的 kind；部署端能否用不讀答案鍵的格式解析器重現，本批只記錄，不下結論。
5. 基礎設施作廢不是模型失敗；逾時與上下文耗盡不是作廢，除非 runner 因沒有任何成功模型呼叫而依既有規則標成 `infra_void`。

## 四、主比較：12B 對 9B 整份全對差

1. 事前指定的主比較只有一個：**12B 減 9B 的每組整份全對數差**。對有效組 `i` 計算 `d_i = x12_i − x09_i`；報告平均差（／組）與分子分母。
2. 區間照 `formal_analysis.py`：組層級 percentile bootstrap 2,000 次、固定種子 20261129、線性內插。
3. 檢定照 `formal_analysis.py`：組層級符號翻轉置換檢定 10,000 次、固定種子 20261130、雙尾、含等值、加一校正。只做這一個主檢定，不做多重比較校正。
4. 這個檢定不宣稱修正第一節第 4 點的重用偏差；結論必須寫「在重用正式批、9B 結果已知的前提下」。

## 五、兩階段離線估算與三選一門檻

1. F_det、升級率、P(大模型整份全對｜小模型觸發)、假放行率、兩階段整份全對數、牆鐘比 ρ、損益兩平升級率 e* 的公式都照 `PREREG_DRAFT_20261130_ROUTING_BASELINE.md` 第六、七、九節與 `routing_baseline_analysis.py`。
2. 三選一門檻也照該草稿第十節：兩階段值得確認批需同時滿足 (i) `d_two` 95% 下界 ≥ −0.1／組、(ii) ρ 點估計 ≤ 0.80 且 95% 上界 < 0.90、(iii) 大模型對小模型整份全對差點估計 ≥ +0.2／組且置換 p < 0.05；若 ρ 95% 下界 ≥ 0.85 或 `d_two` 95% 上界 < −0.1／組則判「直接用較大模型」；其餘、有效組 <40、換模型時間 S 缺、必要統計量無法計算或判準衝突都判「未定」。
3. 判讀對象沿用 #114 草稿的主配對 **m09→m27**；`m09→m12` 與 `m12→m27` 的兩階段數字只描述，不作三選一判讀。本重用批本身沒有量測換模型時間 S；若分析時沒有符合 #114 定義（卸載＋載入＋第一個長上下文請求）的 S，牆鐘門檻依法只能判「未定」，不得補 0 或估計。
4. 27B 之後在 Colab 用同一 78 組、每組 r1/r2 補跑。若 27B 上下文到不了 262,144，所有涉及 27B 的整份全對差、兩階段估算與三選一門檻**只描述，不作確認性判讀**；報告必須明寫實際上下文。即使能到 262,144，也仍需有符合上點的 S 才能作牆鐘三選一。

## 六、冒煙功能擋門（正式發射前）

冒煙只跑序號 1 的 `set_01`、r1 一份，在 1003；只看功能，不看答對率，也不把冒煙格進分析。以下三項都要從紀錄讀到，且不得有任何整份 assistant content 為空、`c0/done.json`／`A/cell.json`／`A/done.json` 標 `infra_void`：

1. 模型至少發出一次工具呼叫：session JSONL 至少一則 assistant message 的 content 含有 `type == "toolCall"`。
2. 工作區的 `report.md` 被寫入：`c0/report.md` 存在、非空，且位元內容不同於教材 `template.md`（若模型只複製模板或未寫入，視為失敗）。
3. 因本任務沒有測試，替代檢查為：`formal_analysis.score_report_text(..., "v2.1")` 能解析 report，且 `filled_lines >= 1`。這只看「有填值」，不看對錯。

任一項失敗、assistant content 為空、或 infra void：不得發射正式兩個 root。冒煙通過只代表功能路徑可用，不代表品質。

## 七、分析資料形狀

1. #114 分析程式要求 root 名為 `routebase_<m09|m12|m27>_<1003|1004>`，且同一 model/host 不能給多個 root。正式批 9B 的 16 個 wave root 與本批兩個 12B root 不直接符合這個形狀；分析前只在私有區建立 symlink 檢視（不複製、不改原 root）：把 8 個同 host 的 9B wave root 的 `cells/set_*` 連到 `routebase_m09_<host>/cells/`，把本批 `cweb12b_q12_<host>` 連成 `routebase_m12_<host>`。symlink 檢視不是新實驗，不得改寫任何 cell。
2. 12B 批次完成後、27B 尚未補跑前，主比較可以用 #114 的 cell 讀取、F_det、pair row 函式與 `formal_analysis` 的 bootstrap／置換函式計算 m09→m12；不得把缺少 m27 當成 harness 錯誤來掩蓋 m09/m12 本身的缺格，兩者分開報告。
3. 27B 補跑後才把三模型六個檢視 root 給 `routing_baseline_analysis.py` CLI 做完整兩階段輸出。若 27B 上下文不足 262,144 或 S 缺，依第五節只描述或判「未定」。
4. 12B 全批完成前，不看 12B report 內容、不彙總 12B verdict 或整份全對；冒煙只做第六節的功能檢查。

## 八、凍結值

| 項目 | 值 |
|---|---|
| 組數 | 78（每台 39） |
| 每組初稿 | r1、r2，共 2 份 |
| 12B model id | `gemma-4-12b-it-qat` |
| agentcfg models.json sha256 | `e61411bbc77c82b65d9fa080188f66063147c892f823bd60cacb212fb6f6da83` |
| 上下文 | 262,144 |
| parallel / jobs | 2 / 2 |
| runner | `ops/d2/run_expT.py` sha256 `1737379e8eeccd01a3ff93c44cc0e442f26fcb8c025a9b835466b59c8641f9ab` |
| scorer v2.1 | `ops/redo/repair_materials/scorer_v2.py` sha256 `3b796b3a0515833d275406752355b4e71d5cf59b634f9102c61392fdf46712ce` |
| scorer rules | `ops/redo/review/SCORER_V2_RULES_20261129.md` sha256 `0eae94972e77cd5564b9c9cab8f411e95a510785a96e47c730ab2aa1dbaa7f10` |
| bootstrap | 2,000 次，seed 20261129 |
| permutation | 10,000 次，seed 20261130 |
| B_cap | 1,600,000 tokens |
