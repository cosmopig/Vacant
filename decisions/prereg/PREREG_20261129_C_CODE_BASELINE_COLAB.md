# PREREG 2026-11-29 — 方向 C：三模型寫程式題配對基線批（Colab；凍結前草稿）

> 狀態：**凍結前草稿，不得直接發射正式批**。本稿只寫事前規則；發射前交辦方必須（i）填入實際 wheel sha256、（ii）補齊 §8 標明缺失的「大對小」門檻數值、（iii）把本檔與六份計畫 commit。冒煙可以在同一份設計下用同一個 wheel 先行驗流程；正式批在本稿凍結前不得發射。
>
> 數值來源：本地 worktree 與目前可見 `origin/*` refs 找不到雲端 Devin C2 的 `PREREG*BASELINE*` 類草稿；§8 的數值依決策方訊息照寫。除 huggingface 公開模型 config 外，本稿不依賴外部資料。

## 1. 用途（只有這三個；寫死）

1. **三模型各自的原生／重開配對基線**：在相同 60 題、每題 3 次上，分別估計 E4B、gemma-4-12B、Qwen3.8-27B 的原生單次 pi（A）通過率與 `vacant do` 重開（P）通過率。每個模型**各自一批、各自 McNemar**；不得把三個模型合併成一個檢定。
2. **路由離線估算**：觸發＝「小模型 P 臂第一次嘗試驗收沒過」。一旦觸發，離線改用較大模型同題同 rep 的原生 A 結果。估計兩階段通過數、升級率，並與「直接用大模型 A」和「小模型自己重開 P」做配對差與區間。小→大組合只有三個：E4B→12B、E4B→27B、12B→27B。
3. **一個事前判讀**：依 §8 的三腿門檻判「值得確認／不值得／未定」。本批只描述＋這一個判讀；**不宣稱產品效果**，不外推到其他模型、題庫、時限、互動使用或實際產品部署。

## 2. 題庫、重複、排序

題庫：`py_mix_pg34_hard26`（polyglot 34＋exercism hard 26＝60 題）。 VM 內路徑 `/srv/redo/bank`；本地唯讀來源只用來核對題名，**不進 git**。

每題 3 次（reps 3）。正式計畫的 `tasks` 欄位必須是下面這份依名稱排序的固定清單，順序本身也是設計的一部分：

`ex_all_your_base、ex_alphametics、ex_bank_account、ex_binary_search_tree、ex_camicia、ex_change、ex_complex_numbers、ex_custom_set、ex_flower_field、ex_killer_sudoku_helper、ex_knapsack、ex_largest_series_product、ex_linked_list、ex_meetup、ex_minesweeper、ex_palindrome_products、ex_pascals_triangle、ex_rail_fence_cipher、ex_rational_numbers、ex_relative_distance、ex_satellite、ex_spiral_matrix、ex_swift_scheduling、ex_tournament、ex_trinary、ex_word_search、pg_affine_cipher、pg_beer_song、pg_book_store、pg_bottle_song、pg_bowling、pg_connect、pg_dominoes、pg_dot_dsl、pg_food_chain、pg_forth、pg_go_counting、pg_grade_school、pg_grep、pg_hangman、pg_list_ops、pg_paasio、pg_phone_number、pg_pig_latin、pg_poker、pg_pov、pg_proverb、pg_react、pg_rest_api、pg_robot_name、pg_scale_generator、pg_sgf_parsing、pg_simple_linked_list、pg_transpose、pg_tree_building、pg_two_bucket、pg_variable_length_quantity、pg_wordy、pg_zebra_puzzle、pg_zipper`

冒煙固定用排序前 2 題 × 1 次：`ex_all_your_base、ex_alphametics`。冒煙不做效果推論，也不得把冒煙格併入正式分母。

## 3. 模型、GPU、後端、思考模式

三個模型各一台 Colab VM，並行；同一個 harness、同一顆 wheel、同一份計畫範本，只換模型與後端欄位。

| 代號 | 模型／量化 | GPU | vLLM 設定 | pi provider／思考模式 |
|---|---|---|---|---|
| E4B | `google/gemma-4-E4B-it-qat-w4a16-ct`，served as `gemma-4-e4b-it-qat` | L4 | `ops/redo/colab/vllm_gemma4_e4b.json` | `colab-vllm-nothink`，`reasoning: off` |
| 12B | `google/gemma-4-12B-it-qat-w4a16-ct`，served as `gemma-4-12b-it-qat` | L4 | `ops/redo/colab/vllm_gemma4_12b.json` | `colab-vllm-nothink`，`reasoning: off` |
| 27B | 優先 `Qwen/Qwen3.8-27B-FP8`；served alias `qwen38-27b` | A100 | `ops/redo/colab/vllm_qwen38_27b_fp8.json` | `colab-vllm-nothink`，`reasoning: off` |

三個模型都使用 `provider_name: colab-vllm-nothink`、`reasoning: off`。`render_models.py` 因此把 pi 模型標成 `reasoning: false` 並送 `samplingParams.reasoning_effort = "none"`；這就是本批寫死的「非思考」設定。27B 仍載入 vLLM 的 `hermes` tool parser 與 `qwen3` reasoning parser；後者只是在輸出真的含 `<think>` 時解析，不把本批改成思考模式。

**27B 退路**：只有當 `Qwen/Qwen3.8-27B-FP8` 在冒煙 VM 上無法載入或 vLLM 無法 ready（例如量化格式／核心不支援或啟動 OOM）時，才可以改用同家族 `RedHatAI/Qwen3.8-27B-INT4` 與 `ops/redo/colab/vllm_qwen38_27b_int4.json`。**不得換成別的模型家族**。若啟用退路，正式發射前在發射補充中記錄：FP8 失敗的完整錯誤摘要、改用 INT4 的時間、兩份 config 的 sha256；所有 27B 結果都標明實際量化，不得與 FP8 混稱。兩份 config 使用相同的 quantization-neutral served alias `qwen38-27b`，讓同一份已凍結計畫不必因退路改字；實際權重由 config 的 `model_id` 與 launch metadata 判定。

**27B `max_model_len = 32768`（FP8 與 INT4 相同）**：公開 HF config 的 `max_position_embeddings`／`model_max_length` 是 262144，但 A100 40GB 放不下接近完整上下文的 FP8 推論。該模型 text config 為 64 層、每 4 層一層 full attention（16 層 full attention）、`num_key_value_heads=4`、`head_dim=256`；僅 full-attention KV 每 token 每序列約 `16×4×256×2(K,V)×2 bytes = 65536 bytes ≈ 64 KiB`。32768 token 的單序列 KV 約 2 GiB，2 條並行上限約 4 GiB；65536 會加倍到單序列約 4 GiB／兩序列約 8 GiB。FP8 權重本身約佔 A100 40GB 的大部分，還要留 CUDA context、vLLM runtime、activation、工具與未量化視覺模組空間。取 32768 是保守且兩個量化版本一致的值；冒煙必須證明它能 ready，不能 ready 就依退路規則處理，不得事後偷偷改上下文。INT4 雖然理論上可放更長，但為避免量化退路同時改變上下文長度，退路也固定 32768。兩份 27B config 另設 `limit_mm_per_prompt` 關閉 image／video 輸入；本批是純文字寫程式題。

## 4. 臂、時限、wheel、agent

- **A**：原生 pi 單次跑到底，總／嘗試上限 1800 秒。
- **P**：外層呼叫 `/opt/redo/rc_venv/bin/vacant do pi --timeout 1800 --attempt-timeout 600`，總 1800 秒、每次內層嘗試 600 秒；外層 arm timeout 1900 秒只為包住啟動與收尾。
- 兩臂的 prompt 完全相同，就是題庫 `instruction.txt`；不加責任、懲罰、路由、模型大小或實驗提示。
- 版本：交辦方從 **auto/redo 現在 HEAD** 建置同一顆 wheel，三個模型都用這顆，以 `launch_batch.sh --extra-wheel` 上傳並安裝到 `/opt/redo/rc_venv`。計畫的 `product_wheel.sha256` 目前是 `TODO_FILL_BEFORE_LAUNCH`；發射前填實際 sha256，且三份正式計畫填入的值必須逐字相同。
- pi config dir 只複製 `models.json`；不載入 Vacant 的 pi 擴充。P 外層 `usage: none`；P 的內層模型呼叫數結案時用 `ops/redo/analysis/p_model_calls.py` 補算，證據不足報 UNKNOWN，不當 0。
- jobs 固定 2。三個模型 GPU／上下文上限不同；跨模型數字只描述，不讀成等條件能力排名。

## 5. 評分、void、排除

- acceptance 使用 workspace tests（`*_test.py`、`test_*.py`），timeout 120 秒；grader timeout 240 秒、每 suite 60 秒；本批 `visible_equals_grader: true`。
- 每個 `(model, task, rep, arm)` 是一格；每個 `(model, task, rep)` 的 A／P 是一對。
- `infra_void` 的格不進分母、逐一列在報告；一對裡任一臂 `infra_void`，整對不計。void 的判定在 `redo.py`，與通過與否無關。
- 若同一批出現兩種評分方式，狀態是 `MIXED_GRADER`：不下結論，查題庫。
- 結果**全部取回本地並核對 archive 完整性後才評分**；不得在 VM 上邊跑邊看通過率，也不得看了一半的數字加 rep、換題、改時限或改模型。

## 6. 分析一：每個模型各自的 P 對 A

對每個模型分別做：180 個 `(task, rep)` 對中，扣除任一臂 void 的對後，`b`＝只有 A 通過的對數、`c`＝只有 P 通過的對數。檢定是**精確雙尾 McNemar**，α＝0.05。三個模型不合併、不互相校正；每個模型各自報 A 通過率、P 通過率、b、c、p、P 的內層平均嘗試數與模型呼叫數（可取得時）。

狀態句型沿用既有 redo／Colab 寫法：

- `EFFECTIVE`：全部對完成（扣 infra_void）、c > b 且 p < 0.05、驗收放行卻錯＝0。只說在這 60 題、這個模型、這個 Colab/vLLM 後端、同樣 1800 秒上限下，P 交出通過成果比 A 多；不說不帶條件的「Vacant 讓 agent 更好」。
- `UNRESOLVED`：完成但 p ≥ 0.05（不論方向），或 A 接近天花板／地板。只記方向與大小；不是負結果。
- `CONTRADICTS`：b > c 且 p < 0.05。不下正向效果結論；停下來回報。
- `INCOMPLETE`：還沒跑完。只能續跑，不能看了一半的數字改計畫。
- `MIXED_GRADER`：同一批裡出現兩種評分方式。不下結論，查題庫。

## 7. 分析二：離線兩階段路由

### 7.1 觸發的逐格重建

對小模型 s 的每個 P 格，從取回 archive 中的外層 cell 目錄找 `attempt_*/logs/vacant-work/restart-*/result.json`（P 臂是外層 single，正常只有 `attempt_1`；glob 仍寫成 `attempt_*` 以免把目錄配置誤記成固定字串）：

- 必須恰好找到一份可解析的 restart `result.json`；`attempts` 必須非空，且第一次記錄是 `attempt == 1`。
- `trigger(s, task, rep) = true` 若且唯若第一次內層嘗試的 `accept` 是 JSON `false`。
- `accept` 是 `true` 時 trigger 為 false。
- `accept` 缺失／`null`、restart result 缺失或多份、JSON 不可解析、attempt 編號不從 1 開始或不連續，該格的 trigger 是 **UNKNOWN**。UNKNOWN 不是失敗，也不是 0；該格從受此格影響的配對分析排除並逐格列出。

這個定義只看**第一次驗收**；即使小模型 P 後來第二次或第三次重開成功，只要第一次 `accept=false`，路由反事實仍然已經觸發，改用大模型 A。反之，第一次 `accept=true` 時採用小模型 P 該格最終已評分結果（理論上第一次驗收過會停止；若最終結果與第一次結果不一致，逐格列為一致性異常，但兩階段結果仍用最終交付的已評分 pass/fail）。

### 7.2 兩階段結果、比較、單位

對路由 s→L（s 小模型、L 大模型）與每個可判定格：

- 若 trigger false：`TWO_STAGE = small-P final pass`，wall 只計 small P 第一次內層 agent `wall_s`。
- 若 trigger true：`TWO_STAGE = large-A pass`（同題同 rep），wall 計 small P 第一次內層 agent `wall_s`＋large A 該格 agent wall。
- 若 trigger UNKNOWN、small P 或 large A 任一所需來源是 void／missing，該格不納入。

單位是**題**：每題 3 次的通過數（0–3）。若一題在任一 rep 缺格或 UNKNOWN，該題從該特定配對比較排除；不同比較的納入題集可分別不同，但都要報 n、排除題名與原因。區間用以題為群集的 paired bootstrap：percentile 95%、2000 次、seed 20261129。若 repo 既有統計碼有同語意函式，直接使用；不得寫另一套不同的區間定義。

對每個 s→L 報：

1. trigger rate／upgrade rate：trigger true 格數 ÷ trigger 可判定格數，附 Wilson 95% 區間（只描述）。
2. 兩階段每題平均通過數。
3. `兩階段 − 直接大模型 A` 的每題通過數差、paired bootstrap 95% 區間。
4. `兩階段 − 小模型自己 P` 的每題通過數差、paired bootstrap 95% 區間。
5. `直接大模型 A − 小模型自己 P` 的每題通過數差；cell 層另做精確雙尾 McNemar（同題同 rep 配對，α＝0.05）作為 §8 的 p。
6. 牆鐘比：以 agent-generation wall 計，`sum(two-stage wall) / sum(direct-large-A wall)`。點估計與區間都用題群集 paired bootstrap；每次重抽內先加總再相除（ratio of sums）。這裡刻意用 agent wall，不包括 harness 驗收與檔案複製 overhead，因為 P 內層第一次驗收時間沒有逐次落盤；這個 estimand 是模型生成時間比，不是端到端 VM 帳單時間比。

## 8. 判讀門檻（數值依決策方訊息；一個事前判讀）

對每一條路由 s→L，三腿如下：

1. `兩階段 − 直接大模型 A` 的每題 3 次通過數差，95% 區間**下界 ≥ −0.1**。
2. 牆鐘比點估計 **≤ 0.80**，且 95% 區間**上界 < 0.90**。
3. `直接大模型 A − 小模型自己 P` 的差：點估計達門檻，且 cell 層精確雙尾 McNemar **p < 0.05**。

> **凍結前缺口（不得發射正式批）**：決策方訊息寫「大對小的差點估計達門檻」，但本地找不到 C2 草稿，訊息本身沒有給這個門檻的數值。這裡**不替決策方猜**。發射前必須由決策方補入門檻 `T_Ls`（單位：每題 3 次的通過數）；未補前本稿維持草稿，正式批不得發射，第三腿只能描述不能判定。

三腿全部成立時，該條路由判為：**「值得確認」**。固定句型：「在這 60 題、這些 Colab/vLLM 後端與 1800 秒上限下，s→L 的離線兩階段估算與直接用大模型 A 的通過數差沒有超過事前容忍下限，且 agent-generation wall 比達到事前門檻，大模型對小模型的差也達到事前門檻；值得用一個真正執行路由的批次確認。」

若不是三腿全過，依序寫：

- **不值得**：若大模型對小模型的差有統計證據卻未達補入的效果門檻，或兩階段對直接大模型的區間上界明確低於 −0.1，或牆鐘比點估計與區間都明確高於門檻。固定句型只說「不值得用這個設計確認」，不說路由一般無效。
- **未定**：其餘情況，包括證據不足、區間跨過門檻、缺格太多、或決策方門檻未補。固定句型只說「未定」，不得寫成「沒有效果」或「一樣好」。

三條路由分別判定；不得因其中一條過了就把另外兩條也說成過。

## 9. Colab 流程閘門與預算看門

正式批之前，每個模型各一台 VM 先跑 2 題 × 1 次冒煙（本稿 §2 的固定兩題）。冒煙必過才發正式。冒煙要驗證 2026-11-24 之後的四個 Colab 流程修正：

1. 結果 archive 排除 bulky workspace copies／`node_modules`，但保留 `cell.json`、`result.json`、logs 與 reports。
2. 大結果 archive 會分段（預設 256 MB）、逐段下載、重組並做 sha256 驗證。
3. 帳號級預算看門存在並運作；第一個帳號地板是 20 單位。
4. keepalive／session-loss 處理是連續三次確認 miss 才宣告 session gone，且有週期快照可支撐 VM-loss recovery。

用量紀律：冒煙結束後先估一次正式批單位消耗；正式跑期間每小時記一次用量。帳號餘額逼近地板前自動停，第一個帳號地板 20 單位。VM 中途遺失時照 harness 續跑規則用快照在同規格 VM 接著跑，並在結果記一筆中斷；不得以重跑覆蓋中斷紀錄。所有結果先取回並通過 archive sha256／完整性檢查，之後才評分。

## 10. 禁止句與界線

任何結果下都不得寫：

- 「證明 Vacant 讓 agent 做得更好」、不帶條件的「Vacant 讓 agent 更好」、或任何產品效果宣稱。
- 「小模型加大模型路由能省錢／省時間」作為一般結論；本批只有三個固定後端、60 題、1800 秒、離線反事實。
- 跨模型等條件能力排名；GPU、上下文長度與量化不同。
- 把 UNKNOWN 當失敗、把 missing 當 0、或把未定寫成沒有效果。

## 11. 發射前補充（凍結時填，格式固定）

- wheel sha256：`TODO_FILL_BEFORE_LAUNCH`
- wheel 來源 commit：`TODO_FILL_BEFORE_LAUNCH`
- 大對小門檻 `T_Ls`：`TODO_FILL_BEFORE_LAUNCH`（單位：每題 3 次的通過數）
- 27B 實際量化：`FP8 / INT4`（若 INT4，附 FP8 失敗摘要）
- 三份正式計畫 sha256：`TODO_FILL_BEFORE_LAUNCH`
- 三份冒煙結果與用量估計：`TODO_FILL_BEFORE_LAUNCH`
