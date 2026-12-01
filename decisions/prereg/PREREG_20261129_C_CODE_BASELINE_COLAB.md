# PREREG 2026-11-29 — 方向 C：三模型寫程式題配對基線批（Colab；分段凍結第二段：E4B jobs 與發射紀錄）

## 變更紀錄

- 2026-11-29 決策方轉述使用者：第一帳號地板 20 取消；U 140→155、安全餘量 5。
- 2026-11-29 決策方：准許錯開發射；採分段凍結；L4 缺貨時 E4B／12B 的 A100 退路順序寫死；孤兒 session 與配機失敗消耗另列。
- 2026-11-29 決策方裁決 A.1：27B 工具解析器改 `qwen3_coder`；新增功能擋門——至少一格同時從紀錄證明模型發出工具呼叫、工作區有檔案寫入、測試載得到模組並實際執行；整格 assistant content 為空或全部 infra void 不得發該模型。E4B 已過；12B 冒煙同樣適用。
- 2026-11-29 決策方裁決 A.2：27B 量化改用同家族 INT4 W4A16（`RedHatAI/Qwen3.8-27B-INT4`）為主，FP8 不用；理由是 A100 無原生 FP8、走降級路徑且 KV 只夠 jobs 1，INT4 與 12B 的 w4a16 同類量化使三模型量化條件更接近；模型身分仍是 Qwen3.8-27B。
- 2026-11-29 決策方裁決 A.3：27B 以 INT4＋`qwen3_coder` 重做冒煙一次；若 INT4 也載不起來或功能擋門不過，停、回決策方，不再換設定。
- 2026-11-29 決策方裁決 B：jobs 選取取消「每輪平均延遲 ≤12 秒」硬門檻；在共同上下文 C 下 KV 容納得下的 jobs 中，選 600 秒撞頂率預估（p90 上下文列、無前綴快取）≤35% 的最大 jobs；兩列延遲只照實描述。正式批某模型 P 臂內層嘗試實際撞 600 秒比例 >50% 時，結論句必加「後端過慢、多數嘗試撞時限」，且該模型不進路由三選一判讀（只描述）。
- 2026-11-29 決策方裁決 C：12B 的 L4 重試滿 2 小時後照退路改 A100 不變；E4B 可在 27B 與 C 定案、E4B jobs 與 C 填入並提交後先凍結發射，不必等 12B。
- 2026-11-29 決策方提供冒煙事實：E4B 功能擋門已過但 KV 讀回指令失敗、容量未取得；12B 功能擋門通過並取得 KV 與探測；27B INT4 重冒煙在 17:54Z 被本方預算看門誤停，之後 A100 多次 Service Unavailable；當時結果仍待填（後續由本日決策方裁決與凍結規則填值補齊）。孤兒機與誤停列非實驗消耗。
- 2026-11-29 決策方裁決 D.1：12B 正式執行首選仍用 L4、jobs 1、每格條件不變，但把 60 題依題目 id 排序後確定性切 3 片（第 i 題 → 片 `i mod 3`，i 從 0 起算）；三個 L4 VM 同時跑，每片跑自己的 20 題 × 每題次數 × 2 臂。單位總量不變、牆鐘約 1/3；片只是執行切分，不進分析，分析合併三片後照原計畫。
- 2026-11-29 決策方裁決 D.2：開不了 3 個 GPU VM 時，能開幾個就切幾片；2 片用 `i mod 2` 並備 `shard2of{0,1}` 計畫。與 27B 的 A100 搶名額時，27B 與 E4B 先跑，12B 分片排後面。
- 2026-11-29 決策方裁決 D.3：只開得了 1 個 GPU VM 時，12B 改上 A100，jobs 用同一條規則重選（撞頂率 ≤35%、KV 容得下），並在 A100 上再冒煙一次；單位估算超出 U＝155 就回決策方，不自行砍重複數。
- 2026-11-29 決策方裁決 D.4：不接受調高 600 秒上限，也不接受只對 12B 降重複數。
- 2026-11-29 決策方裁決 D.5：27B 的 A100 重試到 22:30Z；仍配不到就在 L4 上冒煙 27B INT4（同模型檔、同 vLLM 版本與 `qwen3_coder` parser）並讀回 KV。jobs 1 下容得下 ≥65536 就以 L4 為 27B 執行機，C 照原公式用這個讀回值算，三模型都在 L4，預註冊寫明「A100 配不到」是改機原因與時間；容不下 65536 就不發射 27B，改每小時試一次 A100 並回決策方。
- 2026-11-29 決策方裁決 D.6：C 定案前 E4B 與 12B 都不發射；不得用假設的 C 開跑。
- 2026-11-29 決策方裁決：認可 27B 冒煙在原機以「把 vLLM venv 的 bin 目錄前置到 PATH」修正 vLLM JIT 找不到 `ninja`；模型檔、vLLM 0.30.0、`qwen3_coder` parser 與其他設定不變。
- 2026-11-29 依凍結規則填值：27B INT4＋`qwen3_coder` 在 A100 的冒煙功能擋門 PASS；吞吐＋KV 規則選 27B jobs＝3；共同上下文 C＝131072；27B 執行機＝A100，§9.2 的 L4 退路未觸發。這是分段凍結第一段，規則沒變，不算凍結後更正。
- 2026-11-29 依凍結規則填值：E4B 正式批 23:47:40Z 在 L4（session `redo-cbase_e4b-234740`）以凍結設定啟動 vLLM 0.30.0（`max_model_len 131072`、`max_num_seqs 16`、parser `gemma4`），讀回 `GPU KV cache size: 234,994 tokens, Maximum concurrency for 131,072 tokens per request: 1.79x`；`vllm_server.log` sha256 `ef487c0a72cb970c90048b3cea55050ba7cd8267973265c15fcc47c2f9bfadf3`。`234994 < 3×131072＝393216`，jobs 3 不合格；`234994 < 2×131072＝262144`，jobs 2 不合格；jobs 1 需 `131072 ≤ 234994` 且撞頂率估計 0.2%，故 E4B jobs＝1。這是分段凍結第二段，規則沒變，不算凍結後更正。初次 jobs=3 批次在任何格完成前由交辦方停止（0 個 `cell.json`），執行目錄標 VOID、不進分析、紀錄保留。
- 2026-11-29 依寫死降級順序填值：冒煙後第一次估算（E4B jobs 3）為已花 27.4＋27B(A+P) 22.1＋E4B 7.8＋12B 87.5＝144.8 ≤ 155，故 23:46Z 發射 27B 完整計畫；E4B 降為 jobs 1 後重算為已花 28.9＋27B(A+P) 22.1＋E4B 23.5＋12B 87.5＝162.0 > 155，觸發第一步「27B 只跑 A」；第一步後為 28.9＋27B(A) 4.4＋E4B 23.5＋12B 87.5＝144.3 ≤ 155，不需第二步。27B 完整計畫執行目錄 `c_baseline_q27b_colab_20261129T234626Z` 在 23:5xZ 停止，已完成 9 格，標 SUPERSEDED、不進分析、紀錄保留；A-only 計畫 23:55:35Z 在同一台 A100 以 `--reuse-session` 發射。
- 2026-11-29 發射補充：23:48–23:50Z 三片 12B 在 L4 都被拒，錯誤為 `Allocation refused (precondition failed)… too many active sessions`；這是帳號同時 GPU session 上限（A100＋L4 兩台在跑），不是 L4 缺貨，**不觸發** §9.2 的「L4 重試 2 小時後改 A100」。依裁決 D.2，12B 等名額空出後用兩片計畫 `shard2of{0,1}` 依序在空出的名額上發射。
- 2026-11-29 工具修正紀錄：`launch_batch.sh --reuse-session` 曾在既有 `/opt/redo/rc_venv` 上重建 venv 失敗（`A virtual environment already exists`）；工具改為重用 session 時先把舊 venv 改名保留再建新 venv。選「改名保留」而不是 `--clear`，因為重用同一台 VM 時舊 venv 是前一次冒煙／被取代批次的診斷證據，保留它與今天的人工處置一致，同時讓新 venv 乾淨重建。今天兩次實際發射由交辦方手動把舊 venv 改名為 `rc_venv.smoke_prev`、`rc_venv.q27b_full_prev` 後重發；這是發射工具修正與事實紀錄，不改任何實驗規則。
- 2026-11-30 決策方裁決 E.1：E4B 維持 jobs 1，不以第二次 KV 讀回上調；jobs 規則只准降，且兩段分段凍結已填入，若在看到啟動結果後上調等於事後改規則。
- 2026-11-30 決策方裁決 E.2：27B 維持 A-only；方向 C 的兩個主要比較（大模型原生 A 對小模型原生 A、兩階段對直接用大模型 A）只需要 27B 的 A，27B 的 P 是加分項。結果說明必須寫「27B 的 P 因預算降級未跑」；本稿結果／報告要求節已加入此必要句。
- 2026-11-30 決策方裁決 E.3：U 不上調，照凍結值 155。
- 2026-11-30 決策方裁決 E.4：27B A-only 重新配 A100；六小時內配不到要回決策方。
- 2026-11-30 發射補充：新增「量具備註：同機同設定 KV 讀回不穩」；E4B 同機同設定兩次讀回 234,994／554,847 tokens，27B 探測與正式啟動讀回 486,422／551,958 tokens，原因未查明；不據此改任何凍結值。
- 2026-11-30 發射補充：記入 00:06:48Z 預算看門事故；浪費約 2 單位列非實驗欄。三個舊 state 補 `stopped_utc` 與 `stop_note`，27B A-only 每 10 分鐘重配 A100、最多 6 小時；停批次固定流程另記 `ops/redo/colab/C_BASELINE_RUNBOOK.md`。
- 2026-11-30 決策方裁決（**凍結後說明**）：預算估算改以正式批實測速度為準（單位是真的在花），降級順序仍照 §9.4 凍結順序；第三步的執行方式裁決為 27B A-only 照現行計畫跑完、E4B 改 reps 2 重發、12B 停跑，並新增只看時間、不看對錯的 E4B 操作性停止規則。正文見 §9.4.1，作廢、重配與預算看門修正紀錄見 §11。
- 2026-11-30 決策方裁決（**凍結後說明 9.4.2**）：E4B r2 第一次執行的 VM 於 07:22–07:32Z 被 Colab 端回收（非我方停機），已完成 41/120 組全數遺失、未取回、不進分析；以同一份凍結計畫、新目錄全量重發；盲性補強（狀態行不含通過計數、每小時打包只存不解）；再被回收時的補跑規則與 E4B 重發 45 單位上限寫死於 §9.4.2。

> 狀態：**分段凍結第一、二段已填入（2026-11-29）**。三模型共同上下文 `C=131072`、27B `jobs=3`、27B 實際量化 `INT4 W4A16`、27B 執行機 `A100`（L4 退路未觸發）、E4B `jobs=1` 是凍結值，不得再改；這些是凍結規則輸出或決策方裁決的填值，**不算凍結後更正**。27B INT4 冒煙功能擋門已 PASS。27B 已依 §9.4 寫死降級順序第一步改為只跑 A；完整 A+P 批標 SUPERSEDED、不進分析。
> 發射前仍必須：（i）E4B 以 jobs=1 的本次填值 commit 後才重發；初次 jobs=3 批次已標 VOID；（ii）12B 每片正式 vLLM ready 後讀回 `KV ≥ 131072`（jobs=1）與片間一致性；（iii）補填 27B A-only 啟動讀回、12B 各片讀回值、實際開始／結束時間（UTC）與每小時用量；（iv）把本稿與實際使用的計畫 commit。
> 分段填入的數值是已凍結規則的輸出，**不算凍結後更正**。
>
> 數值來源：本地 worktree 與目前可見 `origin/*` refs 找不到雲端 Devin C2 的 `PREREG*BASELINE*` 類草稿；§8 的數值依決策方 2026-11-29 訊息照寫，C2 草稿尚未公開、C2 將對齊本稿。除 huggingface 公開模型 config 與本稿列名的 repo 內歸檔外，不依賴外部資料。

## 1. 用途（只有這三個；寫死）

1. **三模型各自的原生／重開配對基線**：在相同 60 題、每題 3 次上，分別估計 E4B、gemma-4-12B、Qwen3.8-27B 的原生單次 pi（A）通過率；對實際有跑 P 的模型估計 `vacant do` 重開（P）通過率。**設計上三個模型都跑 A＋P 兩臂；本批在發射時依 §9.4 寫死降級順序第一步把 27B 改為只跑 A，27B 的 P 一律標「未跑」**；每個模型各自一批，有 P 臂的模型各自 McNemar，不得合併成一個檢定。
2. **路由離線估算**：觸發＝「小模型 P 臂第一次嘗試驗收沒過」。一旦觸發，離線改用較大模型同題同 rep 的原生 A 結果。估計兩階段通過比例、升級率，並與「直接用大模型 A」和「小模型自己重開 P」做配對差與區間。小→大組合只有三個：E4B→12B、E4B→27B、12B→27B。
3. **一個事前判讀**：依 §8 的三項判門判「值得做確認批／直接用較大模型／未定」。本批只描述＋這一個判讀；**不宣稱產品效果**，不外推到其他模型、題庫、時限、互動使用或實際產品部署。

## 2. 題庫、重複、排序

題庫：`py_mix_pg34_hard26`（polyglot 34＋exercism hard 26＝60 題）。VM 內路徑 `/srv/redo/bank`；本地唯讀來源只用來核對題名，**不進 git**。

每題 3 次（reps 3）、每題每次 A＋P 兩臂：每模型 60 × 3 × 2＝360 格。正式計畫的 `tasks` 欄位必須是下面這份依名稱排序的固定清單，順序本身也是設計的一部分：

`ex_all_your_base、ex_alphametics、ex_bank_account、ex_binary_search_tree、ex_camicia、ex_change、ex_complex_numbers、ex_custom_set、ex_flower_field、ex_killer_sudoku_helper、ex_knapsack、ex_largest_series_product、ex_linked_list、ex_meetup、ex_minesweeper、ex_palindrome_products、ex_pascals_triangle、ex_rail_fence_cipher、ex_rational_numbers、ex_relative_distance、ex_satellite、ex_spiral_matrix、ex_swift_scheduling、ex_tournament、ex_trinary、ex_word_search、pg_affine_cipher、pg_beer_song、pg_book_store、pg_bottle_song、pg_bowling、pg_connect、pg_dominoes、pg_dot_dsl、pg_food_chain、pg_forth、pg_go_counting、pg_grade_school、pg_grep、pg_hangman、pg_list_ops、pg_paasio、pg_phone_number、pg_pig_latin、pg_poker、pg_pov、pg_proverb、pg_react、pg_rest_api、pg_robot_name、pg_scale_generator、pg_sgf_parsing、pg_simple_linked_list、pg_transpose、pg_tree_building、pg_two_bucket、pg_variable_length_quantity、pg_wordy、pg_zebra_puzzle、pg_zipper`

冒煙固定用排序前 2 題 × 1 次：`ex_all_your_base、ex_alphametics`。冒煙先做吞吐／KV 容量探測，再跑流程格；冒煙不做效果推論，也不得把冒煙格併入正式分母。

12B 正式執行可把上面這份**已依題目 id 排序**的 60 題做確定性分片：位置從 0 起算，第 i 題進片 `i mod 3`；備用 2 片時進片 `i mod 2`。分片只改執行 placement，不改題集、rep、臂、prompt、時限或分析分母；分析必須把同一模型的片合併後照原 60 題計畫計算。

## 3. 模型、GPU、後端、思考模式

三個模型是三條模型線；**准許錯開發射**，且 12B 正式執行首選不是一台未分片 VM，而是最多三個 L4 分片 VM（§9.2）。27B 與 E4B 各一條執行線；12B 的分片只是執行切分。同一份預註冊、同一個共同上下文 C、同一顆 wheel、同樣的題與次數，只有開始時間不同；各 VM 之間不共用狀態，配對是同題同 rep 的離線組合，錯開或分片不影響配對。**C 定案前 E4B 與 12B 都不發射，不得用假設的 C 開跑。E4B 與 12B 首選 L4，27B 首選 A100；只有 §9.2 的退路條件成立時才准改機型。不得改用 T4 或其他機型，也不得為了快改機型。**

| 代號 | 模型／量化 | GPU | vLLM 設定 | pi provider／思考模式 |
|---|---|---|---|---|
| E4B | `google/gemma-4-E4B-it-qat-w4a16-ct`，served as `gemma-4-e4b-it-qat` | 首選 L4；退路 A100（僅 §9.2） | `ops/redo/colab/vllm_gemma4_e4b_cbase.json` | `colab-vllm-nothink`，`reasoning: off` |
| 12B | `google/gemma-4-12B-it-qat-w4a16-ct`，served as `gemma-4-12b-it-qat` | 首選 L4 分片（3 片優先、2 片備用）；只開得 1 個 GPU VM 時退路 A100（僅 §9.2） | `ops/redo/colab/vllm_gemma4_12b_cbase.json` | `colab-vllm-nothink`，`reasoning: off` |
| 27B | `RedHatAI/Qwen3.8-27B-INT4`（INT4 W4A16）；served alias `qwen38-27b`；模型身分仍是 Qwen3.8-27B | 首選 A100；22:30Z 仍配不到時僅依 §9.2 的寫死條件可退 L4 | `ops/redo/colab/vllm_qwen38_27b_int4.json` | `colab-vllm-nothink`，`reasoning: off` |

**27B 一律 vLLM；不用 GGUF／llama.cpp。** 2026-11-29 決策方裁決把原條文「FP8 優先」事前修改為：**同家族 INT4 W4A16（`RedHatAI/Qwen3.8-27B-INT4`）為主，FP8 不用**。理由照寫：A100 無原生 FP8，vLLM 走降級的 weight-only Marlin 路徑，且 KV 只夠 jobs 1；INT4 與 12B 的 w4a16 同類量化，三模型量化條件更接近。模型身分仍是 Qwen3.8-27B，**不得換成別的模型家族**。`ops/redo/colab/vllm_qwen38_27b_fp8.json` 只留作 2026-11-29 冒煙證據、標明不用；正式計畫指到 `ops/redo/colab/vllm_qwen38_27b_int4.json`。兩份 config 使用相同的 quantization-neutral served alias `qwen38-27b`；實際權重由 config 的 `model_id` 與 launch metadata 判定，所有 27B 結果都標明 INT4 W4A16，不得與 FP8 混稱。

**27B 思考模式照既有 Colab 12B／E4B 批。** 原值與出處如下，凍結時不得改：

- `ops/redo/colab/vllm_gemma4_12b.json`：`provider_name = "colab-vllm-nothink"`、`reasoning = "off"`、`tool_call_parser = "gemma4"`、`reasoning_parser = "gemma4"`。
- `ops/redo/plans/confirm2c_vacantdo_rel092_pi_gemma12b_colab.json`：provider 是 `colab-vllm-nothink`，model 是 `gemma-4-12b-it-qat`；該批 jobs 曾是 6，這是 §4 的反面教材，不是本批預設。
- `ops/redo/plans/e4b_hardpy26_vacantdo_rc5_colab.json`：provider 是 `colab-vllm-nothink`，model 是 `gemma-4-e4b-it-qat`。
- 因此 27B 的 pi provider 與思考模式也寫死為 `colab-vllm-nothink`／`reasoning: off`。`render_models.py` 把 pi 模型標成 `reasoning: false` 並送 `samplingParams.reasoning_effort = "none"`。27B 載入 vLLM 的 `qwen3_coder` tool parser 與 `qwen3` reasoning parser；`qwen3_coder` 對應 Qwen3.8 官方 `chat_template.jinja` 的 XML 工具呼叫格式 `<tool_call><function=…><parameter=…>`，這是 2026-11-29 決策方裁決。後者只是在輸出真的含 `<think>` 時解析，不把本批改成思考模式。
- 發射後交辦方必須把 VM 讀回值記入發射補充：rendered `models.json` 的 provider／reasoning 欄位、vLLM ready 檔的 `vllm_argv`、實際 `model_id`／量化；不得只引用本稿。

### 3.1 共同上下文 C（三個模型同一個值；規則寫死）

規則：**`C = min(131072, 27B 在所選 jobs 下 vLLM 能容納的最大 max_model_len)`，下限 65536**。容量判定寫死為：對候選 jobs `j`，取 27B 在該 jobs 下探測到的 vLLM `GPU KV cache size`（tokens）除以 `j` 的整數商，作為每條並行序列可保守容納的長度；`C` 是這個每序列上限與 131072 的較小者。若 27B 在 jobs ≥ 2 時到不了 65536，**先降 27B 的 jobs（降到 1 為止）再談降 C**；連 jobs＝1 都到不了 65536 就停、回決策方。不得為了保住高 jobs 把 C 降到 65536 以下。

27B 首選用 A100 的讀回值決定 C；只有在 §9.2 的「A100 配不到」退路成立時，才用同一模型檔、同一 vLLM 版本與 `qwen3_coder` parser 在 L4 上冒煙後的 KV 讀回值代入同一條公式。改機原因與時間必須寫明是「A100 配不到」；不得用假設的 C 先發 E4B 或 12B。

**E4B 與 12B 也設成同一個 C**：12B 不由 262144、E4B 不由 131072 各自發揮，而是三個模型使用完全相同的 `max_model_len`。本批使用：

- E4B：`ops/redo/colab/vllm_gemma4_e4b_cbase.json`（複製既有 `vllm_gemma4_e4b.json`；既有檔不改）
- 12B：`ops/redo/colab/vllm_gemma4_12b_cbase.json`（複製既有 `vllm_gemma4_12b.json`；既有檔不改）
- 27B：`ops/redo/colab/vllm_qwen38_27b_int4.json`（主用）；`ops/redo/colab/vllm_qwen38_27b_fp8.json` 不用，只留作冒煙證據

**第一段填值（2026-11-29）**：共同上下文 **C＝131072**、27B **jobs＝3**。KV 容量探測在同一台 A100、同模型檔、同 vLLM 版本與 `qwen3_coder` parser 下，以 `--max-num-seqs 3 --max-model-len 131072` 啟動 INT4，ready 250 秒；讀回 `GPU KV cache size: 486,422 tokens, Maximum concurrency for 131,072 tokens per request: 3.71x`，startup log sha256 `09dd83f8782d7924295febfb23e6a48ba8f185b6549dce0951d35614510c1740`。量化是 compressed-tensors INT4 W4A16。`choose_common_context({3: 486422})` → `(131072, 3)`：jobs 3 是吞吐規則允許的最高層，`486422 // 3 = 162140 ≥ 65536`，所以 `C=min(131072, 162140)=131072`；規則由高往低試，jobs 3 即勝出，不需要 jobs 1/2 的容量輸入。27B 執行機＝A100，§9.2 的 L4 退路未觸發。

四份本批設定現在都把 `max_model_len` 填成整數 **131072**：E4B／12B 的兩份 cbase 設定、27B 主用 INT4 設定；FP8 設定仍 **不用**、只留作冒煙證據（也填同一整數以保持可解析）。`vllm_qwen38_27b_int4.json` 的 `max_num_seqs` 填 **3**。`launch_batch.sh` 的實際啟動輸入是 `--vllm-config` 指向的 vLLM 設定檔；正式計畫裡的 `common_context_c: 131072` 只是 provenance 記錄，不是 launch 讀取的欄位。

VM 上仍必須讀回 vLLM 啟動指令的 `--max-model-len`、vLLM 0.30.0 啟動日誌的 `GPU KV cache size: N tokens` 與 `Maximum concurrency for X tokens per request: Yx` 行，寫入發射補充。解析寫死在 `ops/redo/colab/c_baseline_pick_jobs.py` 的 `parse_vllm_startup_capacity`；27B jobs 與 C 的選擇寫死在 `choose_common_context`。E4B 正式啟動已從啟動日誌讀回 `GPU KV cache size: 234,994 tokens`、131072/請求 concurrency 1.79x；jobs 3 需要 393216、jobs 2 需要 262144 都不合格，jobs 1 需要 131072 且撞頂率估計 0.2%，故 E4B jobs＝1。初次 jobs=3 批次在任何格完成前停止，標 VOID、不進分析。12B 在 L4 分片用 jobs 1；smoke 的 `KV=239309` 是 max_model_len 65536 下的讀回，正式啟動 131072 時每片仍必須讀回 **`KV ≥ 131072`**，並核對片間模型／量化／ctx／KV／vLLM 版本一致。

## 4. 臂、時限、wheel、agent、jobs

- **A**：原生 pi 單次跑到底，總／嘗試上限 1800 秒。
- **P**：外層呼叫 `/opt/redo/rc_venv/bin/vacant do pi --timeout 1800 --attempt-timeout 600`，總 1800 秒、每次內層嘗試 600 秒；外層 arm timeout 1900 秒只為包住啟動與收尾。
- 兩臂的 prompt 完全相同，就是題庫 `instruction.txt`；不加責任、懲罰、路由、模型大小或實驗提示。
- 版本：交辦方從 auto/redo commit `e008aae64` 建置同一顆 wheel（`vacant_network-0.9.2-py3-none-any.whl`），三個模型都用這顆，以 `launch_batch.sh --extra-wheel` 上傳並安裝到 `/opt/redo/rc_venv`。計畫的 `product_wheel.sha256` 已填 `7a2c30b79b2a30fb3f797e3624d18a6518c8f1c5ebc5fecc889f3709ed0ee390`、來源 commit `e008aae64`；實際使用的各份計畫填入的值必須逐字相同。
- pi config dir 只複製 `models.json`；不載入 Vacant 的 pi 擴充。P 外層 `usage: none`；P 的內層模型呼叫數結案時用 `ops/redo/analysis/p_model_calls.py` 補算，證據不足報 UNKNOWN，不當 0。

### 4.1 jobs 不由人憑感覺指定（三模型都要）

正式計畫檔的 `providers[].jobs` 現在都是整數：27B＝**3**（四份 27B 正式／降級計畫）、E4B＝**1**、12B＝**1**。原本的 fail-closed 字串已依凍結規則輸出取代；這不是凍結後更正。27B jobs=3 由 2026-11-29 A100 INT4 吞吐探測與 KV=486422、C=131072 的容量條件選出。E4B jobs=1 由 2026-11-29 正式 L4 vLLM 啟動讀回 KV=234994 選出：jobs 3 需 393216、jobs 2 需 262144 都不合格，jobs 1 需 131072 合格且撞頂率估計 0.2%。12B jobs=1 在正式 131072 啟動時必須逐片讀回 `KV ≥ 131072`；A100 單機退路仍必須重冒煙並用同一條規則重選 jobs。理由寫死：2026-11-22 `confirm2c_vacantdo_rel092_pi_gemma12b_colab` 在 L4 上 jobs 6 併發太高，`ops/redo/analysis/turn_latency.py` 對歸檔 run 重算得 P 內層嘗試 268/356＝75.3% 撞 600 秒上限；本批不得重蹈。

每台 VM 在冒煙流程開始時先跑一次既有 `ops/redo/colab/vllm_concurrency_probe.py`：

- `LEVELS = [1,2,3,4,6,8]`；
- `CTX_TOKENS = [5000,21000]`。依據不是舊稿的 `usage.input` 單欄，而是重新讀同兩批歸檔的每輪總上下文。欄位核查寫死：
  - 來源：兩批 archive 中 P 內層 restart attempt 的 `agent_stdout.log`，只取 `type=message_end` 且 `message.role=assistant` 的列；舊稿同款的 pooled n=6139 是排除 11 筆 `stopReason=error` 且 usage 全 0 的錯誤列後的有效列數。
  - 逐列算式在 6139/6139 有效列成立：`usage.totalTokens = usage.input + usage.cacheRead + usage.output`；`usage.cacheWrite` 在全部有效列都是 0。因此本稿把 **`usage.input` 讀作未快取輸入 tokens**，把 **每輪總上下文 tokens（含快取命中、不含當輪輸出）**定為 `usage.input + usage.cacheRead`（等價 `usage.totalTokens − usage.output`）。
  - pooled（n=6139；p90 用 `ops/redo/analysis/turn_latency.py` 同款最近索引取法）：每輪總上下文 median 4841、p90 21253；未快取 `usage.input` median 773、p90 3454。分批數字：E4B hardpy26（n=2799）總上下文 median 5717、p90 28771，未快取 median 775、p90 3629；confirm2c polyglot（n=3340）總上下文 median 4319.5、p90 18251，未快取 median 714、p90 3336。
  - 5000／21000 是 pooled 每輪總上下文 median 4841／p90 21253 四捨五入到千。`vllm_concurrency_probe.py` 每個請求加 salt 避免前綴快取；這讓探測比真跑（真跑有大量前綴快取）偏保守，**這是刻意的**；
- `ROUNDS = 2`、`MAX_TOKENS = 400`；MODEL 填該 VM 的 served alias。

選擇規則寫死（2026-11-29 決策方裁決 B，取代舊 12 秒規則）：用 `ops/redo/colab/c_baseline_pick_jobs.py`，吃探測輸出 JSON＋歸檔每次嘗試回合數；可選但正式使用時必須給 KV 容量參數。該層有 probe transport error 就不合格。**取消「每輪平均延遲 ≤12 秒」硬門檻**；ctx5000 與 ctx21000 兩列延遲只在輸出與本稿照實描述。新規則是：在共同上下文 C 下 **KV 容納得下的 jobs** 當中（`GPU KV cache size ≥ jobs × C`），選「600 秒撞頂率預估 ≤35%」的**最大** jobs。撞頂率預估方法寫死：用既有歸檔的 hardpy26／polyglot 同題 pi 跑的**每次 P 內層嘗試回合數**分佈，逐個計算 `回合數 × 該 jobs 的 p90-context row mean_s > 600` 的比例；這裡的每輪延遲**固定取 p90 上下文（ctx_tokens=21000）那一列、無前綴快取的平均延遲**，不是各 context row 的最大值。

本稿寫死的歸檔來源是兩批，合起來正好覆蓋 26 個 hardpy 與 34 個 polyglot 題族：

- `e4b_hardpy26_vacantdo_rc5_colab`：plan sha256 `cb0012349ce91daa84594e59b8bbf997b2da077f66ce4736b3a23207a7166119`；repo 內 report 檔 sha256 `1bd4ab7886cb52850e88f418c93c4b5538e368b31a776d23a727d47a8187a947`。
- `confirm2c_vacantdo_rel092_pi_gemma12b_colab`：plan sha256 `3da3a7eeaecbda2fb1376a3a24ea3a00d010ebc6943d9a9b4c1c965912ff9042`；repo 內 report 檔 sha256 `e43bbf648d61ead95117966f2ca00dae6ba5530836eb160f7aa112df965f9949`。

回合數抽取定義：每個 P 內層 restart attempt 的 `agent_stdout.log` 中 `turn_start` 事件數。兩批 pooled n=606、無缺失 log；排序後 counts JSON 的 sha256 是 `817687e100b4b57466ea3ebe5bf95d059f1259ea22440f6210fc5b48921e6aa8`。 pooled histogram 為 `{2:2, 3:2, 4:20, 5:102, 6:42, 7:44, 8:39, 9:51, 10:33, 11:42, 12:33, 13:31, 14:32, 15:25, 16:22, 17:26, 18:12, 19:6, 20:11, 21:9, 22:2, 23:7, 24:3, 25:3, 26:4, 27:2, 31:1}`。若發射時這兩個歸檔不可用，替代只用冒煙 2 題觀察到的回合數，且在發射補充標記 **WEAK**；不得把弱估計講成同等強度。若沒有任何 jobs 同時滿足 KV 條件與撞頂率條件，程式輸出 `selected_jobs=null`：不得發射，停下來回決策方。

2026-11-29 冒煙輸出（完整文字照抄在 §9.5）：12B 的撞頂率部分是 jobs 1（jobs1 27.2%、jobs2 58.6%）；12B smoke KV＝239,309 tokens 是 65536 設定下讀回，正式 C=131072 啟動仍要逐片讀回 `KV ≥ 131072`。E4B 的撞頂率部分是 jobs 3（jobs3 27.2%、jobs4 44.7%），但這只是未加 KV 限制的輸出；正式 vLLM 啟動讀回 `KV=234994` 後，jobs 3／2 都不合格、jobs 1 合格且撞頂率 0.2%，故 E4B 最終 jobs＝1。27B 的撞頂率部分是 jobs 1–3 可選、最大 jobs 3；帶 `KV=486422`、`C=131072` 重跑後 `selected_jobs=3`。共同上下文 **C=131072**、27B **jobs=3** 與 E4B **jobs=1** 已填實，不再是占位。

## 5. 評分、void、排除

- acceptance 使用 workspace tests（`*_test.py`、`test_*.py`），timeout 120 秒；grader timeout 240 秒、每 suite 60 秒；本批 `visible_equals_grader: true`。
- 每個 `(model, task, rep, arm)` 是一格；每個 `(model, task, rep)` 的 A／P 是一對。
- `infra_void` 的格不進分母、逐一列在報告；一對裡任一臂 `infra_void`，整對不計。void 的判定在 `redo.py`，與通過與否無關。
- 若同一批出現兩種評分方式，狀態是 `MIXED_GRADER`：不下結論，查題庫。
- **上下文撞頂的格**：主分析照「未交出通過的成果」計為**未通過、留在分母**。判定寫死：一格的任一計入嘗試，其 pi 紀錄最後錯誤（`usage.final_error`，來自 `message_end.message.errorMessage`；也就是 redo 報告 `final_errors_counted_as_attempts` 的同一來源）含不分大小寫的 `context length exceeded`（典型原文 `400 context length exceeded`）時，該格記為 context-overflow。這不是 `infra_void`；此分類沿用 `ops/redo/redo.py` 對 `400 context length exceeded` 的既有處理（非連線類模型錯誤算嘗試、列入 `final_errors_counted_as_attempts`；selftest 的 `t_ctxlen` 固定這個行為）。另報逐模型的撞頂格數；並做一個**排除撞頂格的敏感度版本**，只描述，不改 §8 判讀。
- 結果**全部取回本地並核對 archive 完整性後才評分**；不得在 VM 上邊跑邊看通過率，也不得看了一半的數字加 rep、換題、改時限或改模型。

## 6. 分析一：每個模型各自的 P 對 A

對每個實際有跑 P 的模型分別做：180 個 `(task, rep)` 對中，扣除任一臂 void 的對後，`b`＝只有 A 通過的對數、`c`＝只有 P 通過的對數。檢定是**精確雙尾 McNemar**，α＝0.05。模型間不合併、不互相校正；每個有 P 的模型各自報 A 通過率、P 通過率、b、c、p、P 的內層平均嘗試數與模型呼叫數（可取得時）。27B 因第一步降級只跑 A，沒有這個 McNemar。

狀態句型沿用既有 redo／Colab 寫法：

- `EFFECTIVE`：全部對完成（扣 infra_void）、c > b 且 p < 0.05、驗收放行卻錯＝0。只說在這 60 題、這個模型、這個 Colab/vLLM 後端、同樣 1800 秒上限下，P 交出通過成果比 A 多；不說不帶條件的「Vacant 讓 agent 更好」。
- `UNRESOLVED`：完成但 p ≥ 0.05（不論方向），或 A 接近天花板／地板。只記方向與大小；不是負結果。
- `CONTRADICTS`：b > c 且 p < 0.05。不下正向效果結論；停下來回報。
- `INCOMPLETE`：還沒跑完。只能續跑，不能看了一半的數字改計畫。
- `MIXED_GRADER`：同一批裡出現兩種評分方式。不下結論，查題庫。

若因 §9.4 降級導致 27B 沒有 P：三模型並列表中 27B 的 P 格與 McNemar 一律標「未跑」；不補、不插補、不把 A-only 報告裡由 schema 產生的配對數字當效果檢定。

結果與報告必要句：「27B 的 P 因預算降級未跑」；2026-11-30 凍結後說明再加一條必要句：「12B 因實測速度超出預算未跑」。兩句都不得省略；不得把缺少 P 寫成 P 無效，也不得把 12B 未跑寫成 12B 無效或能力不足。

**後端過慢事後條款（2026-11-29 決策方裁決 B，防 confirm2c 重演）**：正式批某模型 P 臂內層嘗試實際撞 600 秒的比例 **>50%** 時，該模型結論句必加「後端過慢、多數嘗試撞時限」，且該模型**不進路由三選一判讀**（只描述）。撞 600 秒的判定方式寫死：從 P 格外層 cell 目錄下 `attempt_*/logs/vacant-work/restart-*/result.json` 讀 `vacant do` 逐次紀錄；`attempts[]` 內 `timed_out=true` 且 `time_limit_s=600` 的內層嘗試才算撞 600 秒。分母是這些 restart result 中有布林 `timed_out` 欄位的內層嘗試；缺失或不可解析的紀錄列 UNKNOWN，不得當 0。此條款只改結論措辭與路由判讀資格，不改完成格納入、通過／未通過或 void 判定。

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
- 若 trigger UNKNOWN、small P 或 large A 任一所需來源是 void／missing，該格不納入兩階段對比。

**分析單位是題；所有通過率差都用百分點。**對一個特定對比，先取兩邊共同完成、非 missing、非 `infra_void`、且所需 trigger 不是 UNKNOWN 的 rep；一題在該對比的通過比例＝這些共同 rep 中通過的 rep 數 ÷ 共同 rep 數。兩邊沒有任何共同完成 rep 的題，從該特定對比排除。**有效題＝該模型對兩邊都有完成格的題；在本稿的配對計算中，至少要有 1 個兩邊共同完成的 rep 才算該對比的有效題**；每個對比都要報有效題數 n、逐題共同 rep 數、排除題名與原因。不同對比的納入題集可分別不同。這裡的「完成格」指 cell 已收尾且不是 missing／`infra_void`；兩階段對比另要求 trigger 可判定。

區間與檢定寫死，不因 reps 3／reps 2 改變：

- 題層級 paired bootstrap：percentile 95%、**2000 次、seed 20261129**；每次以題為單位重抽。
- 題層級配對 sign-flip 置換檢定：雙尾、**20000 次、seed 20261129**；每次在一題內隨機交換兩邊標籤。這是 §8 大模型原生對小模型原生差的 p 值來源；不再用 cell 層 McNemar 做路由門檻。

對每個 s→L 報：

1. trigger rate／upgrade rate：trigger true 格數 ÷ trigger 可判定格數，附 Wilson 95% 區間（只描述）。
2. 兩階段每題平均通過比例。
3. `兩階段 − 直接大模型原生 A` 的通過率差（百分點）與題層級 bootstrap 95% 區間。
4. `大模型原生 A − 小模型原生 A` 的通過率差（百分點）與題層級 bootstrap 95% 區間，並給題層級置換檢定 p。這是 §8 第一腿的「大對小」。
5. `小模型自己重開 P − 兩階段` 的通過率差（百分點）與題層級 bootstrap 95% 區間；**只描述**，不進入 §8 的三項判門。27B 若因降級無 P 不影響這項，因為 P 來自小模型。
6. 牆鐘比：以 agent-generation wall 計，`sum(two-stage wall) / sum(direct-large-A wall)`。點估計與區間都用題群集 paired bootstrap；每次重抽內先加總再相除（ratio of sums）。這裡刻意用 agent wall，不包括 harness 驗收與檔案複製 overhead，因為 P 內層第一次驗收時間沒有逐次落盤；這個 estimand 是模型生成時間比，不是端到端 VM 帳單時間比。

若實際執行 §9.4 的 reps=2 降級，每題通過比例的 rep 分母自然是 2 或較少的共同完成 rep；**門檻仍用同一組百分點數值，不換算**。若 27B 只跑 A，涉及 27B P 的欄位標「未跑」，但 27B 作為大模型的 A 格仍可用於 E4B→27B／12B→27B 的 direct-large-A 反事實。

## 8. 判讀門檻（決策方 2026-11-29 數值；一個事前判讀）

門檻一律用**通過率的百分點**定義，與每題幾次無關：reps 3 與 reps 2 版使用同一組數值，不換算。分析單位＝題（每題的通過比例）；區間用 §7.2 寫死的題層級 bootstrap，檢定用同節寫死的題層級置換檢定。三組模型對——E4B→12B、E4B→27B、12B→27B——**各自判定、不合併**。

有效題數寫明：每一個對比各自計算「兩邊都有完成格」的題數；完成格指 cell 已收尾且不是 missing／`infra_void`，兩階段對比另要求 trigger 可判定。三項判門涉及的對比中，**任一有效題數 < 40，該模型對一律未定**。

**「值得做確認批」**須三項同時成立：

1. `大模型原生 A − 小模型原生 A` 的通過率差，點估計 **≥ +10 個百分點**，且題層級置換檢定 **p < 0.05**。
2. `兩階段 − 直接用大模型原生 A` 的通過率差，95% 區間下界 **≥ −5 個百分點**。
3. 牆鐘比（兩階段 ÷ 直接大模型）點估計 **≤ 0.80**，且 95% 區間上界 **< 0.90**。

**「直接用較大模型」**：牆鐘比 95% 區間下界 **≥ 0.85**，或 `兩階段 − 直接大模型原生 A` 的通過率差 95% 區間上界 **< −5 個百分點**。

其餘一律**「未定」**。`小模型自己重開 P − 兩階段` 的差與區間必須另報，但只描述；不進入上述判定。

固定句型：

- 值得做確認批：「在這 60 題、這些 Colab/vLLM 後端與 1800 秒上限下，s→L 的離線兩階段估算達到事前百分點與牆鐘門檻；值得用一個真正執行路由的批次確認。」
- 直接用較大模型：「在這個離線反事實設計下，s→L 沒有達到兩階段值得確認的事前門檻，且證據指向直接用較大模型；這不是路由一般無效的結論。」
- 未定：「未定。」不得寫成「沒有效果」或「一樣好」。

三條路由分別判定；不得因其中一條過了就把另外兩條也說成過。數值來源為決策方 2026-11-29 訊息；C2 草稿尚未公開，C2 將對齊本則。

## 9. Colab 流程閘門、發射順序、機型退路、預算看門、用量估算

### 9.1 錯開發射與分段凍結

2026-11-29 分段凍結第一段已完成：27B 在 A100 上以 INT4 W4A16＋`qwen3_coder` 重做冒煙並通過本節功能擋門；吞吐與 KV 容量讀回依 §4.1／§3.1 的凍結規則選出 27B jobs=3 與共同上下文 C=131072，填入計畫與 vLLM 設定。FP8 不用；若 INT4 載不起來或功能擋門不過本應停並回決策方，實際結果是 INT4 PASS。A100 在 22:20:45Z 配到，§9.2 的 L4 退路未觸發。27B 完整 A+P 正式批在 23:46Z 依當時用量估算發射；之後因 §9.4 第一步降級改為 A-only，完整批標 SUPERSEDED，見 §9.4 與 §11。

E4B／12B 的 2026-11-29 L4 冒煙與探測已完成且功能擋門都過；共同上下文 **C=131072** 現已定案，不得用別的值。分段凍結第二段已完成：E4B 正式批 23:47:40Z 在 L4（session `redo-cbase_e4b-234740`）以 `max_model_len 131072`、`max_num_seqs 16`、parser `gemma4`、vLLM 0.30.0 啟動，讀回 `GPU KV cache size: 234,994 tokens`、131072/請求 concurrency 1.79x；jobs 3／2 的 KV 需求分別是 393216／262144，都不合格，jobs 1 合格且撞頂率估計 0.2%，故 E4B jobs＝1。初次 jobs=3 批次在任何格完成前停止（0 個 `cell.json`），執行目錄標 VOID、不進分析、紀錄保留；E4B 必須用本次 jobs=1 填值 commit 後重發。12B 在 L4 分片用 jobs 1，每片需要 `KV ≥ 131072`；12B 仍照 §9.2 的分片數、讀回一致性、填入、提交與冒煙擋門。E4B／12B 的 vLLM ready／KV 讀回值照 §11 記錄，但不重新決定 C。

這種分段填入**不算凍結後更正**：選取規則在本稿凍結，探測後填入的是規則輸出的數值，規則沒有改。錯開發射與 12B 分片不改變實驗設計：同一份預註冊、同一個共同上下文 C、同一顆 wheel、同樣的題與次數，只是開始時間與執行 placement 不同。所有執行 VM 之間不共用狀態；A／P 與路由配對都是同題同 rep 的離線組合，錯開或分片不影響配對。各模型／各片實際開始／結束時間（UTC）填 §11.2。

冒煙要驗證 2026-11-24 之後的四個 Colab 流程修正：

1. 結果 archive 排除 bulky workspace copies／`node_modules`，但保留 `cell.json`、`result.json`、logs 與 reports。
2. 大結果 archive 會分段（預設 256 MB）、逐段下載、重組並做 sha256 驗證。
3. 帳號級預算看門存在並運作。
4. keepalive／session-loss 處理是連續三次確認 miss 才宣告 session gone，且有週期快照可支撐 VM-loss recovery。

**功能擋門（2026-11-29 決策方裁決 A.1）**：每個模型的冒煙 run root 用 `ops/redo/colab/c_baseline_functional_gate.py` 判定；至少要有一格同時從紀錄讀到三項——「模型發出工具呼叫」「工作區有檔案被寫入」「測試載得到模組並實際執行」。任何模型出現整格 assistant content 為空，或全部 infra void，**不得發該模型**。E4B、12B、27B 的 2026-11-29 冒煙都已通過；27B 通過的是 INT4＋`qwen3_coder` 在 A100 上重做的一次，同一格 `ex_all_your_base/r1/A` 同時證明三項。

### 9.2 機型退路、12B 分片與 GPU 名額（順序寫死）

E4B **首選 L4**。若配不到 L4，背景重試 L4 最多 2 小時；仍配不到，才准改用 **A100**。A100 來源取較早可得者：27B 那台跑完後接著用同一台，或另配一台 A100。退路成立時，jobs 一樣在實際使用的 A100 上探測後由 §4.1 的同一條選取規則決定。

12B **首選 L4 分片**，不是一台未分片 L4：

1. **3 片（首選）**：12B 仍用 L4、jobs 1、每格條件不變；把 60 題依題目 id 排序後確定性切 3 片，位置從 0 起算，第 i 題 → 片 `i mod 3`。三個 L4 VM 同時跑，每片跑自己的 20 題 × 每題次數 × 2 臂；reps 3 時每片 120 格，三片合計仍是 360 格。單位總量不變，牆鐘約 1/3。正式計畫是 `ops/redo/plans/c_baseline_g12b_shard{0,1,2}_colab.json`；每題 2 次降級版是 `ops/redo/plans/c_baseline_g12b_r2_shard{0,1,2}_colab.json`。切片程式是 `ops/redo/colab/c_baseline_make_shards.py`。
2. **開不了 3 個 GPU VM**：能開幾個就切幾片。2 片時同一批排序題的第 i 題 → 片 `i mod 2`，使用備用計畫 `ops/redo/plans/c_baseline_g12b_shard2of{0,1}_colab.json`（r2 版 `c_baseline_g12b_r2_shard2of{0,1}_colab.json`）。與 27B 的 A100 搶名額時，**27B 與 E4B 先跑，12B 分片排後面**。
3. **只開得了 1 個 GPU VM**：12B 改上 A100，jobs 用 §4.1 同一條規則在該 A100 上重選（撞頂率 ≤35%、KV 容得下），並必須在 A100 上再冒煙一次、再過 §9.1 功能擋門。單位估算超出 U＝155 就停、回決策方；**不自行砍重複數**。

每一片的 VM 讀回值——實際 `model_id`、量化、`--max-model-len`／共同上下文 C、`GPU KV cache size`／concurrency 行、vLLM 版本——必須一致；不一致的片作廢重跑，不得把不一致的片插補或合併。**片只是執行切分，不進分析**；分析把同一 12B 的所有片合併後照原 60 題計畫與 §6–§8 計算，分片不是實驗條件、不得逐片下效果結論。

27B **首選 A100**。A100 的 INT4 重冒煙配機重試到 22:30Z；仍配不到時，才准在 **L4** 上冒煙 27B INT4，且必須是同模型檔、同 vLLM 版本與 `qwen3_coder` parser。讀回 KV 後：若 jobs 1 下容得下 ≥65536，就以 L4 為 27B 的執行機，C 照 §3.1 原公式用這個 L4 讀回值算，三模型都在 L4，發射補充寫明「A100 配不到」是改機原因與時間；若容不下 65536，**不發射 27B**，改每小時試一次 A100 並回決策方。**實際結果：A100 在 22:20:45Z 配到，早於 22:30Z 截止；27B 執行機＝A100，L4 退路未觸發。**

理由寫死：使用者要求善用 Colab；L4／A100 缺貨與 GPU 名額不可控；分片只縮牆鐘、不改實驗設計。A100 單價較高，用量估算必須用實際機型照實重算，仍受 U＝155 與本節既定降級順序約束。**不得改用 T4 或其他機型；不得為了快把已配到 L4 的模型改到 A100；不接受調高 600 秒上限；不接受只對 12B 降重複數。**實際機型、GPU 名額、L4／A100 重試起訖、分片數與退路成立時間寫入發射補充。

**2026-11-29 12B 發射補充**：23:48–23:50Z 三片 12B 在 L4 的申請都被拒，錯誤為 `Allocation refused (precondition failed)… too many active sessions`。當時 A100（27B）與 L4（E4B）兩台 GPU session 在跑，因此這是帳號同時 GPU session 上限，不是 L4 缺貨；**不觸發**本節「L4 背景重試滿 2 小時後改 A100」。依裁決 D.2，12B 等名額空出後用兩片計畫 `shard2of{0,1}`，在空出的名額上依序發射；兩片的正式 vLLM 讀回一致性仍照本節檢查。

### 9.3 孤兒 session 與非實驗消耗

Colab 已知狀況：申請可能回錯（例如 `Service Unavailable`）但其實已配到機器，形成孤兒 session 空燒。處理寫死：重試腳本必須使用帶該模型名稱前綴的 session 名稱；每次申請失敗後，先清掉該前綴下的殘留 session，再進下一次申請；只能清殘留 session，不得清掉正在跑或結果尚未取回的實驗 session。清理時間、使用的前綴、清掉的 session 數與當次錯誤摘要都寫入發射補充。

正式跑期間每小時記一次用量。每小時用量紀錄必須把非實驗消耗（孤兒機、配機失敗、本方預算看門誤停）**另列一欄**：這類消耗不算進實驗格的單位估算，但算進 U＝155。2026-11-29 27B INT4 重冒煙的孤兒機與 17:54Z 看門誤停也照這一欄記，不得混進實驗格成本。

### 9.4 預算與降級

**預算（決策方定，數值寫死）**：只用第一個帳號 `colab`；colab2 餘額 0.00。 本批上限 **U＝155 單位**；替第二步（網頁擷取 27B）保留 **R＝48**；**安全餘量 5 單位**只為停機前能把結果取回，**不是保留額度**（208.24 − 155 − 48 ≈ 5）。**看門門檻＝發射時餘額 − 155**；帳號級看門的硬地板是 **5**。交辦方在冒煙前啟動帳號級預算看門，把硬地板設為 5、把本批花費上限設為 155，並在發射補充記錄發射時餘額、門檻與實際指令。既有 `ops/redo/colab/ops_scripts/colab_launch.sh` 與 `ops/redo/colab/colab_queue.json` 仍寫著舊的第一帳號地板／上限預設；本批**不得照那些預設啟動**，實際發射命令或佇列副本必須明確使用硬地板 5、上限 155。到頂時：已完成且取回的格照算，未完成的不補、不插補，報告列未完成數。

**規模規則（降級順序寫死）**：冒煙後估一次。估算公式寫死：`估計單位＝所有實際執行 VM 各自實際機型的 單位/小時 × 估計時數 相加`；未分片時 `估計時數＝冒煙每格平均牆鐘秒 × 該模型正式格數 ÷ 選定 jobs ÷ 3600`。12B 分片時對每片分別用該片正式格數計算後加總；在相同每格牆鐘與 jobs 下，分片只把三片的牆鐘並行化，**不減少總 VM-小時或總單位**。若 E4B／12B 依 §9.2 使用 A100，估算必須用 A100 單價照實重算，不得沿用 L4 單價。12B 因「只開得了 1 個 GPU VM」改上 A100 時，若估算超出 U＝155，停、回決策方，不自行砍重複數。若估計單位超過 U＝155：

1. 第一步：**27B 改回只跑 A 臂**，使用 `ops/redo/plans/c_baseline_q27b_aonly_colab.json`；27B 的 P 最不需要。
2. 仍超過，第二步：**三模型一起改每題 2 次**，使用 `ops/redo/plans/c_baseline_e4b_r2_colab.json`、`c_baseline_g12b_r2_colab.json`、`c_baseline_q27b_r2_colab.json`；若 27B 在第一步已降，27B 改用 `c_baseline_q27b_aonly_r2_colab.json`。
3. 再超過：停、回決策方。

**2026-11-29 實際估算與降級紀錄（同一條寫死公式）**：單位／小時用帳號讀到的實際用量率 A100 8.16、L4 2.33；冒煙每格平均牆鐘 27B 81.3 秒、27B 的 A 格 32.05 秒、E4B 100.75 秒、12B 375.6 秒；正式格數每模型 360，27B A-only 180。冒煙後第一次估算（E4B jobs 3）：已花 27.4＋27B(A+P) 22.1＋E4B 7.8＋12B 87.5＝**144.8 ≤ 155**，故 23:46Z 發射 27B 完整計畫。E4B 依 KV 降為 jobs 1 後重算：已花 28.9（208.24−179.32）＋27B(A+P) 22.1＋E4B(jobs 1) 23.5＋12B 87.5＝**162.0 > 155**，觸發第一步；27B 改只跑 A 臂後：已花 28.9＋27B(A) 4.4＋E4B 23.5＋12B 87.5＝**144.3 ≤ 155**，不需第二步。27B 完整計畫執行目錄 `c_baseline_q27b_colab_20261129T234626Z` 在 23:5xZ 停止，已完成 9 格，標 SUPERSEDED、不進分析、紀錄保留；27B A-only（`c_baseline_q27b_aonly_colab.json`）23:55:35Z 在同一台 A100 以 `--reuse-session` 發射。

**不得用別的方式降**：不得只降某個模型的題數或次數；除 §9.2 寫死的機型退路外不得換機型；不得調高 600 秒內層嘗試上限；不得只對 12B 降重複數。27B A-only 計畫為配合既有 paired-harness schema，`pair` 寫 `["A","A"]`，但 `arms` 只有 A；這只是 schema 編碼，實際不會跑 P 格，也不得有第二個臂。若使用者之後補了 colab2，**尚未開始的 27B 部分**可移到 colab2（同計畫、同 jobs），並可把 27B 的 P 臂補回（用原本含 P 的 27B 計畫的 P 臂）；移轉條件只看 colab2 餘額是否 ≥ 該部分估算單位＋5 安全餘量，不看任何結果。

VM 中途遺失時照 harness 續跑規則用快照在同規格 VM 接著跑，並在結果記一筆中斷；不得以重跑覆蓋中斷紀錄。所有結果先取回並通過 archive sha256／完整性檢查，之後才評分。

#### 9.4.1 凍結後說明：預算改以實測速度估（2026-11-30）

**性質**：這是凍結後說明；不回頭改冒煙資料、題庫、臂、時限、jobs、模型、共同上下文 C、評分或分析判準。凍結時沒有正式批實測速度；2026-11-30 決策方裁決：**預算以實測速度為準（單位是真的在花），降級順序照凍結的走。**

**(a) 實測速度**。冒煙估算沿用已凍結的每格 100.75 秒。冒煙只有 2 題 × A/P 共 4 格；決策方本次提供的四格牆鐘轉述值為 37.8、40.0、77.1、248.9 秒，0 格逾時。E4B 正式批 `c_baseline_e4b_colab_20261130T001430Z`（jobs 1、L4）從 VM ready（2026-11-30 00:17:46Z）到 01:37Z 只完成 6/180 組（12 格），約 400 秒／格，約是冒煙估算的 4 倍（本稿重算用 ≈3.97）。

**(b) 重估與降級**。公式同 §9.4，只把每格牆鐘換成實測比例 ≈3.97 倍；機型單價用實際用量率 L4 2.33／小時、A100 8.16／小時。01:50Z 讀數已花 35.7（208.24−172.53），U＝155 的餘量約 119.3。原規模重估：E4B reps 3 約 93、12B 約 347（87.5×3.97）、27B A-only 約 17.5，合計超出。降級第二步（三模型全部 reps 2）：E4B 約 62、12B 約 231，仍超出，因此進入第三步。決策方對第三步的執行方式裁決為：

- 27B A-only 照現行計畫 `ops/redo/plans/c_baseline_q27b_aonly_colab.json` 跑完；
- E4B 改用 `ops/redo/plans/c_baseline_e4b_r2_colab.json`（reps 2，jobs 1）重發；
- 12B 停跑。

重估總計為 35.7＋62.1＋17.5≈115.3 ≤ 155。結果／報告要求節（§6）已加入必要句：**「12B 因實測速度超出預算未跑」**，與既有的「27B 的 P 因預算降級未跑」並列；兩者都不是效果或能力結論。

**(c) 操作性停止規則（只看時間、不看對錯）**。E4B r2 重發後，依 `cell.json` 的 `ended` 排序的前 30 格完成時，若其中 attempt 的 `timed_out` 旗標為真的格數超過 15 格（>50%），就停機並回報決策方。理由：那種情況下 E4B 的結果會和本機 12B 網頁批一樣只反映「做不完」，不值得再花約 60 單位。檢查只讀 `cell.json` 的 `timed_out`、`wall_s`、`ended`，不讀通過與否。此計畫的外層 attempt 時限是 A 1800 秒、P 1900 秒（不是網頁批的 600 秒；也不是 §4 的 P 內層單次 600 秒），本規則用的是 `timed_out` 旗標，也就是撞到該計畫自己的時限。檢查腳本是私有操作腳本；檢查結果（`GATE_PASS` 或 `GATE_TRIP` 與計數）事後記進 §11。

**(d) 4 倍慢的原因調查（只查設定與時間，不看結果）**。設定與凍結值相符：E4B 正式啟動讀回 `max_model_len 131072`、`max_num_seqs 16`、parser `gemma4`、vLLM 0.30.0、`GPU KV cache size: 554,847 tokens`（≥ jobs 1 × 131072），log sha256 `c713c899a4d660b175ec4bcae98423bb84dedaafafcb837c9bb5b68566822e3a`。本次以程式逐欄比對 `ops/redo/plans/c_baseline_smoke_e4b_colab.json` 與 `ops/redo/plans/c_baseline_e4b_colab.json`：除 id、題目、重複次數與發射／填值 metadata 外，`arms`、`pair`、`attempt_timeout_s`、`agent`、`acceptance`、`grader`、`providers` 都相同。冒煙 vLLM 用的是 65536 的私有設定（§9.5 已記），正式是 131072。

每格模型呼叫數、每秒 token、逾時格數**無法取得**：預算看門停機快照打包的是 `/srv/redo/run`，但重用 session 的批次寫在 `/srv/redo/runs/<batch>`，快照是空的（tar 只有一個空的 `run/` 目錄）；session 已被停掉，vLLM 日誌也沒取回。可說的只有：冒煙只有 2 題，樣本小，不代表 hard26 題庫；較大的上下文（131072 對 65536）允許更長的對話，可能是原因之一（**未驗證**）。結論（決策方 2026-11-30 定稿措辭）：**設定與凍結值相符、原因未明（快照遺失）**；照 (b)、(c) 走。

#### 9.4.2 凍結後說明：E4B r2 第一次執行被 Colab 端回收、重發與補跑規則（2026-11-30）

**性質**：凍結後說明；不改計畫、題目、臂、時限、jobs、模型、共同上下文 C、評分或分析判準。決策方 vacant-hope 2026-11-30 裁決。

**(a) 事實**。E4B r2（`c_baseline_e4b_r2_colab.json`，reps 2，jobs 1，L4）於 2026-11-30T02:05Z 發射（批次目錄 `c_baseline_e4b_r2_colab_20261130T020304Z`）。前 30 格逾時檢查 GATE_PASS（0/30）。07:22:48Z 起 kernel exec 失敗，07:32:51Z 連續三次查不到 session：**VM 被 Colab 端回收，不是我方停機**。預算看門最後一筆 need 23 < 上限 120，未觸發；逾時檢查未觸發。原因未明。
- 最後一次狀態（07:08:52Z）：41/120 組完成。當時的 keepalive 只在批次完成時抓回、中途不存檔，因此**已完成的 41 組全數遺失、未取回、不進分析**。本地 state 已補 `stopped_utc`／`stop_note`（原檔另存），批次目錄寫 VOID_NOTICE，紀錄保留。
- **曝光範圍（照實）**：交辦方在 keepalive 狀態行看過 A／P 的累計通過計數。看到的最後一組是 07:08:52Z 的 `41/120 對  A=11/42  P=14/41  b=1 c=4  infra_void 對=0`（早先各次狀態行同格式，數字較小）。交辦方**沒有看過逐格內容**。重發是同一份凍結計畫的**全量重跑**，不因上述數字改任何設定。

**(b) 盲性補強（重發起適用）**。keepalive 改用私有腳本 `colab_keepalive_fetch4.sh`：
- 不呼叫 `poll_batch.sh`（它會把含通過計數的 STATUS 寫進日誌與 `poll/`）。改為在 VM 上只數完成組數、逾時格數、infra_void 格數，狀態行只有 `N/120 對  timeouts=…  infra_void=…`；
- 每 60 分鐘把 VM 上的 run 目錄打包抓回 `snapshots/hourly_<ts>.tar.gz`，驗 sha256 後記進 `snapshots/HOURLY_SHA256.txt`；**只存、不解、不評分**；
- 批次完成（`BATCH_DONE.json`）後才抓回結果並停機。
修改列入發射紀錄（§11）。

**(c) 再被回收時的補跑規則（現在寫死）**。
1. 以**最後一次成功抓回**的每小時打包為準。在新 VM 上，把該打包還原到 run 目錄，再以同一份凍結計畫續跑。`redo.py` 對已有 `cell.json` 的格直接沿用，半成品整格重做，所以**只補跑尚未完成的格**。
2. 新 VM 的讀回（模型檔、`max_model_len`、`max_num_seqs`、KV ≥ 131072、vLLM 版本、parser）必須與凍結值相符，不符就停、回決策方。
3. 已完成的格不重跑、不擇優。
4. 每一格記錄它是在哪一台 VM 上跑的。分析只描述 VM 分布，不檢定 VM 差異。

**(d) 上限**。E4B 重發（含可能的補跑）最多再花 **45 單位**：重發時帳號餘額 129.46，預算看門地板設為 84.46，跌破就停。超過時方向 C 以「E4B 未完成」結案、回決策方。前 30 格逾時檢查（§9.4.1(c)）照舊。

### 9.5 冒煙結果（2026-11-29 決策方提供；數字照抄）

- 27B FP8（A100，16:30–17:28Z）：每輪 assistant content 為空（輸出約 50 token、content `[]`、stopReason stop）；A 兩格各約 2 秒結束；P 四次 infra void（工作區沒動、測試載不到模組）。vLLM `tool_call_parser=hermes`；Qwen3.8 官方 `chat_template.jinja` 用 XML 工具呼叫 `<tool_call><function=…><parameter=…>`（vLLM `qwen3_coder` 格式）。A100 無原生 FP8，vLLM 走 weight-only Marlin；`GPU KV cache size: 72,817 tokens`（65536/請求可容 1.11x）。探測（無前綴快取）：ctx5000 jobs1/2/3/4/6/8＝12.7/16.1/21.3/24.8/33.1/41.2 秒；ctx21000＝24.0/52.8/90.7/111.6/162.1/210.4 秒。
- **E4B**（L4，16:45–17:24Z）：功能擋門已過（見 amend5 已寫）。KV 讀回指令當時失敗（`colab exec` 回錯），**E4B 的 KV 容量未取得**：正式發射時從 vLLM 啟動日誌補讀，若 `KV < jobs×C` 就照規則降 jobs。功能細節：4 格實跑、wall 37.7/77.0/39.9/248.4 秒。探測 ctx5000＝9.4/12.1/13.5/15.7/20.0/24.2；ctx21000＝19.5/31.5/43.4/55.6/79.0/98.2。撞頂率估計（歸檔回合數 n=606，sha 817687…）：jobs1 0.2%、2 6.9%、3 27.2%、4 44.7%、6 65.0%、8 72.3%。依裁決 B 的新規則，E4B 這組數字在未加 KV 限制時選 jobs 3；正式填入仍要套用實際 KV／C 條件。
- **12B**（L4，17:49–19:06Z；L4 第 8 次重試才配到）：功能擋門通過（4 格實跑、正常結束：wall A 23.2／106.5 秒、P 27.7／1344.9 秒，P alphametics rc 40）。`GPU KV cache size: 239,309 tokens`（65536/請求可容 3.65x）。探測（無前綴快取）ctx5000 jobs1/2/3/4/6/8＝16.7/23.0/27.4/33.4/45.7/57.2 秒；ctx21000＝44.3/74.0/104.3/134.7/197.2/255.4 秒。
- **選 jobs（新規則；撞頂率用 p90 列）**：12B → **jobs 1**（撞頂率 jobs1 27.2%、jobs2 58.6%）；E4B → **jobs 3**（jobs3 27.2%、jobs4 44.7%）。以下 `ops/redo/colab/c_baseline_pick_jobs.py` 輸出照抄；輸入回合數為歸檔 n=606、sha 817687…。這兩次輸出產生時共同上下文 C 尚未定案，因此只是撞頂率部分，未帶 KV/C 參數；E4B 當時仍須補 KV 條件（後續正式啟動已補齊並降為 jobs=1，見 §3.1／§4.1）。12B 的 KV＝239,309 tokens 是 max_model_len 65536 下的 smoke 讀回，不是正式 C=131072 啟動的容量證明；正式每片仍須讀回 `KV ≥ 131072`。

  12B：

  ```text
  selected_jobs=1
  selected_latency_upper_envelope_s=44.300 (descriptive)
  selected_latency_basis_s=44.300 (p90 context row)
  selected_cap_rate_estimate=0.272277
  level jobs=1: ctx5000_mean=16.700s ctx21000_mean=44.300s upper_envelope=44.300s cap_rate=0.272277 errors=0 eligible=True
  level jobs=2: ctx5000_mean=23.000s ctx21000_mean=74.000s upper_envelope=74.000s cap_rate=0.585809 errors=0 eligible=False
  level jobs=3: ctx5000_mean=27.400s ctx21000_mean=104.300s upper_envelope=104.300s cap_rate=0.792079 errors=0 eligible=False
  level jobs=4: ctx5000_mean=33.400s ctx21000_mean=134.700s upper_envelope=134.700s cap_rate=0.960396 errors=0 eligible=False
  level jobs=6: ctx5000_mean=45.700s ctx21000_mean=197.200s upper_envelope=197.200s cap_rate=0.993399 errors=0 eligible=False
  level jobs=8: ctx5000_mean=57.200s ctx21000_mean=255.400s upper_envelope=255.400s cap_rate=0.996700 errors=0 eligible=False
  ```

  E4B：

  ```text
  selected_jobs=3
  selected_latency_upper_envelope_s=43.400 (descriptive)
  selected_latency_basis_s=43.400 (p90 context row)
  selected_cap_rate_estimate=0.272277
  level jobs=1: ctx5000_mean=9.400s ctx21000_mean=19.500s upper_envelope=19.500s cap_rate=0.001650 errors=0 eligible=True
  level jobs=2: ctx5000_mean=12.100s ctx21000_mean=31.500s upper_envelope=31.500s cap_rate=0.069307 errors=0 eligible=True
  level jobs=3: ctx5000_mean=13.500s ctx21000_mean=43.400s upper_envelope=43.400s cap_rate=0.272277 errors=0 eligible=True
  level jobs=4: ctx5000_mean=15.700s ctx21000_mean=55.600s upper_envelope=55.600s cap_rate=0.447195 errors=0 eligible=False
  level jobs=6: ctx5000_mean=20.000s ctx21000_mean=79.000s upper_envelope=79.000s cap_rate=0.650165 errors=0 eligible=False
  level jobs=8: ctx5000_mean=24.200s ctx21000_mean=98.200s upper_envelope=98.200s cap_rate=0.722772 errors=0 eligible=False
  ```

- **27B INT4 重冒煙**：17:32Z 配到 A100 後在 17:54Z 被**本方預算看門誤停**（看門因無 ETA 套預設 17 小時估成 109 單位；已修：啟動腳本可用 `COLAB_FLOOR`／`COLAB_WATCH_ARGS` 覆寫，冒煙用 `--default-hours 2`）；之後 18:00–18:25Z A100 六次 Service Unavailable（18:10Z 又清一台孤兒）。
  - 18 次 A100 重試（19:22–22:19Z）；第 18 次腳本記成 Service Unavailable，但 Colab 實際在 **22:20:45Z 配到 A100**（session 有建、LAUNCH_OK）。重試腳本的失敗判定讀錯，這是本方工具瑕疵，記錄即可。
  - **第一次啟動失敗**（22:22–22:26Z）：vLLM 在 CUDA graph 記憶體剖析時 JIT 編譯找不到 `ninja`（`FileNotFoundError: 'ninja'`）。`ninja` 在 `/content/venv-vllm/bin`，但 VM 的 PATH 沒有這個目錄。**原機修正**：在 PATH 前加上 `/content/venv-vllm/bin` 後重跑同一批次（22:43Z），模型檔、vLLM 0.30.0、`qwen3_coder` parser、所有設定都沒變。決策方 2026-11-29 認可此修正。
  - **重跑結果**：vLLM ready；冒煙 2 題 × 1 次（A 與 P），22:47–22:52Z，`redo_rc=0`，狀態 `A=1/2 P=1/2 infra_void 對=0`。`ops/redo/colab/c_baseline_functional_gate.py` → `functional_gate=PASS cells=4`（工具呼叫、寫檔、測試實跑三項同一格 `ex_all_your_base/r1/A`）。結果 tarball sha256 `ca0daf643267a0d67f54edbe2e6e43cea8afd2c8c02bc14362f0391887c4fb60`。
  - 冒煙 vLLM（max_num_seqs 2、max_model_len 65536）：`GPU KV cache size: 517,461 tokens, Maximum concurrency for 65,536 tokens per request: 7.90x`。
  - **吞吐探測的偏離與處理**：既有 cprobe 保活腳本會直接在冒煙用的 vLLM（max_num_seqs 2）上探 jobs 1–8，jobs ≥3 的請求會排隊、讀數無效。因此改為：冒煙結束、抓回結果後不停機，**在同一台 VM、同模型檔、同 vLLM 版本與 parser 下只改 `--max-num-seqs 8`、`--max-model-len 65536` 重啟 vLLM**，再跑 `ops/redo/colab/vllm_concurrency_probe.py`（LEVELS [1,2,3,4,6,8]、CTX_TOKENS [5000,21000]、ROUNDS 2，同預註冊）。該次啟動 `GPU KV cache size: 454,656 tokens`（65,536 可容 6.94x）；ready 時的啟動日誌 sha256 `51146b5508c2048a7e3dbb3e7b24aac234820426c4aab68be62715f899497dbb`（之後日誌含探測流量，抓回的完整檔 sha256 `5d67db62f212b750ef6fe054c652e8b836f3a89edf3746eb63c58a935215522b`）。
  - 探測（無前綴快取，0 錯誤）：ctx5000 jobs1/2/3/4/6/8＝9.2/12.2/15.0/17.8/23.4/28.9 秒；ctx21000＝19.5/32.5/45.4/58.2/84.0/109.7 秒。
  - 歸檔回合數：原檔不在本機；由預註冊 §4.1 寫死的 pooled histogram 重建排序 counts（n=606），`json.dumps(list)` 預設格式的 sha256＝`817687e100b4b57466ea3ebe5bf95d059f1259ea22440f6210fc5b48921e6aa8`，與預註冊一致。
  - `c_baseline_pick_jobs.py` 撞頂率（p90 列）：jobs1 0.17%、jobs2 7.9%、jobs3 27.2%、jobs4 44.7%、jobs6 65.0%、jobs8 79.2%；吞吐規則可選 jobs 1–3，最大＝3。
  - **KV 容量探測（§3.1）**：同一台 VM 以 `--max-num-seqs 3 --max-model-len 131072` 重啟，ready（250 秒）；`GPU KV cache size: 486,422 tokens, Maximum concurrency for 131,072 tokens per request: 3.71x`；啟動日誌 sha256 `09dd83f8782d7924295febfb23e6a48ba8f185b6549dce0951d35614510c1740`。量化 compressed-tensors（INT4 W4A16）。
  - `choose_common_context({3: 486422})` → `(131072, 3)`：jobs 3 是吞吐規則允許的最高層，`486422 // 3 = 162140 ≥ 65536`，C＝min(131072, 162140)＝131072。規則由高往低試，jobs 3 即勝出，不需要 jobs 1/2 的容量輸入。帶 KV 參數重跑 `c_baseline_pick_jobs.py --kv-cache-tokens 486422 --common-context-c 131072` → `selected_jobs=3`。
  - 27B 執行機＝A100（首選，§9.2 退路未觸發）。
  - 冒煙 VM 在探測後保留不停（保活腳本 `colab_keepalive_hold.sh`，私有），以便 27B 正式批用 `launch_batch.sh --reuse-session` 接續在同一台 A100；保留期間的閒置用量列入非實驗欄。
- 這些非實驗消耗（孤兒機、誤停、27B 冒煙 VM 在探測後保留不停的閒置用量）列進每小時用量的非實驗欄。
- 舊規則（12 秒上包絡）在三模型都選不出 jobs（`selected_jobs=null`）。

## 10. 禁止句與界線

任何結果下都不得寫：

- 「證明 Vacant 讓 agent 做得更好」、不帶條件的「Vacant 讓 agent 更好」、或任何產品效果宣稱。
- 「小模型加大模型路由能省錢／省時間」作為一般結論；本批只有三個固定後端、60 題、1800 秒、離線反事實。
- 跨模型等條件能力排名；GPU、KV 容量與量化不同（本批刻意把 max_model_len 設成同一個 C，但這不代表三個後端等價）。
- 把 UNKNOWN 當失敗、把 missing 當 0、或把未定寫成沒有效果。

## 11. 發射前補充（凍結時與發射後填，格式固定）

### 11.1 補充欄位

- wheel sha256：`7a2c30b79b2a30fb3f797e3624d18a6518c8f1c5ebc5fecc889f3709ed0ee390`
- wheel 來源 commit：`e008aae64`
- 三模型共同上下文 C＝`131072`、27B jobs＝`3`；KV 容量輸入 `{3: 486422}`；`choose_common_context({3: 486422})` 完整輸出 `(131072, 3)`；KV 探測 VM 讀回 startup log sha256 `09dd83f8782d7924295febfb23e6a48ba8f185b6549dce0951d35614510c1740`（`--max-num-seqs 3 --max-model-len 131072`，ready 250 秒，`GPU KV cache size: 486,422 tokens`，131072/請求 concurrency 3.71x）。
- 三模型選定 jobs：27B＝3、E4B＝1（正式啟動 KV=234994；jobs 3 需 393216、jobs 2 需 262144 均不合格，jobs 1 合格且撞頂率估計 0.2%）、12B＝1（正式啟動每片需 `KV ≥ 131072`）。27B probe 的 vLLM ready 啟動日誌 sha256 `51146b5508c2048a7e3dbb3e7b24aac234820426c4aab68be62715f899497dbb`、含探測流量完整檔 sha256 `5d67db62f212b750ef6fe054c652e8b836f3a89edf3746eb63c58a935215522b`；probe 輸出原檔不在本機，不偽造 sha256，量測值照 §9.5。12B／E4B probe 輸出 sha256：12B `cfb6906acd6168704bd380186844fcaa9a3c6d884ea61d30acc47327409b5b7b`、E4B `dc73c5d167f8ba24a0d2eff24b62d175e51c14fd662beffc04ed6f6845fb9cb9`。
- 600 秒上限撞頂率估計輸入：歸檔 pooled counts n=606；原檔不在本機，由 §4.1 histogram 重建排序 counts，`json.dumps(list)` sha256 `817687e100b4b57466ea3ebe5bf95d059f1259ea22440f6210fc5b48921e6aa8`。27B `choose_jobs` 帶 `--kv-cache-tokens 486422 --common-context-c 131072` 完整輸出：

  ```text
  selected_jobs=3
  selected_latency_upper_envelope_s=45.400 (descriptive)
  selected_latency_basis_s=45.400 (p90 context row)
  selected_cap_rate_estimate=0.272277
  level jobs=1: ctx5000_mean=9.200s ctx21000_mean=19.500s upper_envelope=19.500s cap_rate=0.001650 errors=0 eligible=True kv_required=131072 kv_ok=True
  level jobs=2: ctx5000_mean=12.200s ctx21000_mean=32.500s upper_envelope=32.500s cap_rate=0.079208 errors=0 eligible=True kv_required=262144 kv_ok=True
  level jobs=3: ctx5000_mean=15.000s ctx21000_mean=45.400s upper_envelope=45.400s cap_rate=0.272277 errors=0 eligible=True kv_required=393216 kv_ok=True
  level jobs=4: ctx5000_mean=17.800s ctx21000_mean=58.200s upper_envelope=58.200s cap_rate=0.447195 errors=0 eligible=False kv_required=524288 kv_ok=False
  level jobs=6: ctx5000_mean=23.400s ctx21000_mean=84.000s upper_envelope=84.000s cap_rate=0.650165 errors=0 eligible=False kv_required=786432 kv_ok=False
  level jobs=8: ctx5000_mean=28.900s ctx21000_mean=109.700s upper_envelope=109.700s cap_rate=0.792079 errors=0 eligible=False kv_required=1048576 kv_ok=False
  ```
- 27B 實際量化：`RedHatAI/Qwen3.8-27B-INT4`，compressed-tensors INT4 W4A16；FP8 不用。FP8 失敗摘要與 INT4 冒煙重做結果見 §9.5（INT4 功能擋門 PASS）。
- 2026-11-30 決策方裁決補充：E4B 維持 jobs 1，不以第二次 KV 讀回上調（規則只准降；兩段已凍結，事後上調等於看結果改規則）；27B 維持 A-only（兩個主要比較只需要 27B 的 A，P 是加分項，結果說明必寫「27B 的 P 因預算降級未跑」）；U 維持凍結值 155；27B A-only 重配 A100，六小時內配不到回決策方。
- E4B VM 讀回值（初次 jobs=3、VOID）：L4 session `redo-cbase_e4b-234740`，2026-11-29 23:47:40Z 啟動正式 vLLM；凍結設定為 provider `colab-vllm-nothink`／reasoning `off`、vLLM 0.30.0、`max_model_len 131072`、`max_num_seqs 16`、parser `gemma4`。啟動日誌讀回 `GPU KV cache size: 234,994 tokens, Maximum concurrency for 131,072 tokens per request: 1.79x`；`vllm_server.log` sha256 `ef487c0a72cb970c90048b3cea55050ba7cd8267973265c15fcc47c2f9bfadf3`。jobs 3／2 不合格、jobs 1 合格，E4B jobs＝1。初次批次在任何格完成前停止（0 個 `cell.json`），標 VOID、不進分析、紀錄保留。完整 rendered `models.json` 與逐字 `vllm_argv` 若交辦方補回，追加於此，不把本次未提供的欄位偽裝成已逐字讀回。
- 12B VM 讀回值：不適用；12B 因實測速度超出預算停跑，未發射正式片。
- 27B 完整計畫正式啟動讀回（SUPERSEDED）：同模型檔 `RedHatAI_Qwen3.8-27B-INT4`、`max_model_len 131072`、`max_num_seqs 3`、parser `qwen3_coder`、vLLM 0.30.0；`GPU KV cache size: 551,958 tokens, Maximum concurrency for 131,072 tokens per request: 4.21x`（≥ 3×131072）；log sha256 `caeed091374f6d116b7494c9d390c2b05dcbb7cb6042d9e4bba2442692e0bde4`。正式格執行目錄 `/srv/redo/runs/c_baseline_q27b_colab_20261129T234626Z`，與冒煙的 `/srv/redo/run` 分開。凍結設定為 provider `colab-vllm-nothink`／reasoning `off`；完整 rendered `models.json` 與逐字 `vllm_argv` 若交辦方補回，追加於此。27B A-only 啟動讀回：模型檔 `RedHatAI_Qwen3.8-27B-INT4`、`--max-model-len 131072`、`--max-num-seqs 3`、`--tool-call-parser qwen3_coder`、vLLM 0.30.0；`GPU KV cache size: 486,422 tokens, Maximum concurrency for 131,072 tokens per request: 3.71x`（≥ 3×131072）、`Available KV cache memory: 15.99 GiB`、模型載入 16.84 GiB；讀回時 GPU 用 35392/40960 MiB，計算行程只有一個 `VLLM::EngineCore`；log sha256 `951a287474773009600641482133ad40dfd7f66275cf67657b31d15cb36ca0d7`。
- 實際使用的正式計畫 sha256（`sha256sum` 檔案值；括號內為 `launch_batch.sh` 寫入 launch metadata 的 canonical `plan_sha256`）：27B 完整 A+P（SUPERSEDED）`ad110f9a070a8431e01e124ac465ee546f2691727b636e15a68f218b46f30ef0`（canonical `56158cb48d81f92df8537f14888821f826513d5b1b8cda540efa0d04cefc8d96`）；27B A-only `39c6e158eb1ed5bbd84f03b047d43c7bfc71de9038ecd0c8d9fe211f14f6e856`（canonical `6eeb30cfec25e6f8eb7c9fad01bdc70cfdfc97cde617ce0f64bbe46b9c56adef`）；E4B jobs=1 正式計畫 `0215d5f8e60b75bc53cb14ac09e2d57ebde46c7b678e2b950b9e4a7b4bf5f97e`（canonical `eeb2e99467115e8a0bbf8e871cada350949b8283a8fd6cec8ec622e56af5871c`）；E4B r2 降級備用 `84c9d44e72542ae3e36b0125f0532e663b0bf765fd6d33288ceb2c4c0fd7194c`（canonical `c2cace503448a990ecc4e8381619b4a93b0323265d395b719acd4b78b47d80eb`）；E4B 初次 VOID jobs=3 使用的舊檔案值 `e9c85edfb068f01f37f2e2b74161bfc0ab41bae533a6a98e198c6321eecd4650`（canonical `c97a40548c0780c8c6092ad96515ec84308da07f68598c46234c0840ca558f7b`）。
- 三份冒煙結果：已填 §9.5；每格平均牆鐘 27B 81.3 秒、27B A 格 32.05 秒、E4B 100.75 秒、12B 375.6 秒；用量估計與第一步降級已填 §9.4：27B 改 A-only，未觸發第二步 reps=2。
- L4 重試起訖、是否進入 A100 退路、實際機型：27B A100 22:20:45Z 配到、未退 L4；E4B 實際 L4；12B 三片 L4 申請在 23:48–23:50Z 因帳號同時 GPU session 上限被拒，非 L4 缺貨，未觸發 A100 退路，待名額後用兩片計畫。
- 孤兒 session 清理紀錄（時間、前綴、數量、錯誤摘要）：既有 27B 冒煙孤兒／誤停事實見 §9.5；本次 12B 是名額拒絕，無 orphan session 清理；其他逐次清理仍待交辦方補。
- 27B INT4 重冒煙結果：功能擋門 PASS（詳 §9.5）；A100 在 2026-11-29 22:20:45Z 配到，早於 22:30Z 截止；未因「A100 配不到」改 L4，27B 執行機＝A100。
- 12B 實際分片數、使用的片計畫檔、各片 VM 讀回一致性（模型／量化／ctx／KV／vLLM 版本）與不一致片作廢重跑紀錄：尚未發射；三片申請因帳號名額被拒後，依裁決 D.2 等待空出的名額，預定使用 `c_baseline_g12b_shard2of0_colab.json` 與 `c_baseline_g12b_shard2of1_colab.json` 依序發射；讀回一致性：不適用；12B 因實測速度超出預算停跑，未發射正式片。

### 量具備註：同機同設定 KV 讀回不穩

- E4B，同一台 L4（session `redo-cbase_e4b-234740`），同一份凍結設定（`max_model_len 131072`、`max_num_seqs 16`、vLLM 0.30.0）：
  - 第一次啟動（2026-11-29 23:53Z，該 VM 的第一個 vLLM、無前一個 vLLM 行程）：`GPU KV cache size: 234,994 tokens`（1.79x）；當時 `vllm_server.log` sha256 `ef487c0a72cb970c90048b3cea55050ba7cd8267973265c15fcc47c2f9bfadf3`。該日誌之後被重啟覆寫，`Available KV cache memory`、模型載入記憶體與 GPU 占用**未取得**（照實寫未取得）。
  - 第二次啟動（2026-11-30 00:16Z，由 vm_setup 依 PID 檔停掉前一個 vLLM 後重啟）：`Model loading took 10.13 GiB`、`Available KV cache memory: 9.22 GiB`、`GPU KV cache size: 554,847 tokens`；讀回時 `nvidia-smi` 顯示 L4 23034 MiB 中用 20750 MiB，計算行程只有一個 `VLLM::EngineCore`（20742 MiB），無殘留行程；日誌 sha256 `c713c899a4d660b175ec4bcae98423bb84dedaafafcb837c9bb5b68566822e3a`。
  - 兩次讀回差 2.4 倍；原因未查明。
- 27B，同一台 A100：§3.1 KV 探測（`max_num_seqs 3`、131072）讀回 486,422 tokens；正式完整批與 A-only 啟動（同參數）都讀回 551,958 tokens（log sha256 `caeed091…0bde4`、`8737a7ff…fda1`）。
- **不據此改任何凍結值。**給下一份 Colab 預註冊的備註：KV 以「連續兩次讀回的較小值」為準。

### 預算看門事故（2026-11-30 00:06:48Z）

- 2026-11-30 00:06:48Z，帳號預算看門 `colab_budget_watch.py` 把已被取代的 27B 完整批（`c_baseline_q27b_colab_20261129T234626Z`；交辦方只在 VM 上停了行程、未在本地 state 標停止）仍算作在跑，以其舊進度估 116 單位，加 A-only 116、E4B 26，得 need 258 > balance 176.69 − margin 10，於是快照並停掉共用的 A100 session；27B A-only 的進度隨 VM 消失（看門的停機快照保留在私有區）。浪費約 2 單位，列非實驗欄。
- 處理：三個舊 state（被取代的 27B 完整批、E4B VOID、被停的 A-only）補上 `stopped_utc` 與 `stop_note`（原檔另存 `state.pre_stopmark.json`）。27B A-only 自 00:2xZ 起每 10 分鐘重配 A100，最多 6 小時。

### 作廢與重配紀錄（2026-11-30 01:37–01:42Z）

1. `c_baseline_e4b_colab_20261130T001430Z`：2026-11-30 01:37:20Z 被預算看門停（need 246 > balance 173.19 − margin 10）；完成約 12 格但沒取回，標 **VOID、不進分析**。本地 state 已補 `stopped_utc`／`stop_note`；原檔另存 `state.pre_stopmark.json`。
2. `c_baseline_g12b_shard2of1_colab_20261130T014202Z`：看門停掉 E4B 後，名額守候腳本自動發射 12B 2of1，01:4xZ 配到 L4；交辦方在批次開始前停掉 session（沒有 `state.json`），目錄寫 `VOID_NOTICE`，決策方認可。12B 之後依 §9.4.1 停跑，不補發。
3. 27B A-only 重配 A100：00:19Z 起每 10 分鐘試，t1–t8 都是 A100 `Service Unavailable`，**t9 在 2026-11-30 01:41:09Z 配到**；這是新 VM，不是重用 session。執行目錄 `/srv/redo/run`；本地目錄 `c_baseline_q27b_aonly_colab_20261130T014109Z`。另一個本地目錄 `c_baseline_q27b_aonly_colab_20261130T013118Z` 只有 staging（t8 配機失敗），照實列出。這次啟動的 vLLM 讀回（交辦方 2026-11-30 01:5xZ）：模型檔 `RedHatAI_Qwen3.8-27B-INT4`、`--max-model-len 131072`、`--max-num-seqs 3`、`--tool-call-parser qwen3_coder`、vLLM 0.30.0；`GPU KV cache size: 486,422 tokens, Maximum concurrency for 131,072 tokens per request: 3.71x`（≥ 3×131072＝393,216）、`Available KV cache memory: 15.99 GiB`、模型載入 16.84 GiB；讀回時 GPU 用 35392/40960 MiB，計算行程只有一個 `VLLM::EngineCore`；log sha256 `951a287474773009600641482133ad40dfd7f66275cf67657b31d15cb36ca0d7`。KV 與 §3.1 探測值相同（486,422），與先前兩次正式啟動（551,958）不同，屬量具備註所述的不穩，不改凍結值。

### 預算看門修正紀錄（2026-11-30；非實驗工具）

預算看門是私有操作腳本，不是實驗工具；本節只記行為，不記私有路徑或指令細節。

- 瑕疵 1：不分機型，一律用 `--price 6.4`／小時估。2026-11-30 01:37Z 的 need 246＝剩 174 組 ÷ 實測 4.5 組／小時 × 6.4；若用 L4 2.33，約 90，單獨 E4B 不會觸發停機。修正：依 state 的 `gpu` 欄計價（A100 8.16、L4 2.33，其他機型才用 `--price`）。
- 瑕疵 2：停機快照固定打包 `/srv/redo/run`。修正：改為打包該批 state 的 `remote_run_root`。
- 修正後 2026-11-30 01:50:33Z 重啟看門，第一筆：balance 172.53、need 33（27B A-only，A100 預設 4 小時）。修改前的版本另存保留（私有）。

### 完成批次的結果取回、盲性 keepalive 與快照紀錄（2026-12-01）

- 27B A-only（重配）：2026-11-30 01:41:09Z 配到 A100，批次 `2026-11-30T01:41:24Z` 開始，`2026-11-30T05:26:52Z` 結束，`redo_rc=0`；結果 tarball sha256 `9f1aae6422bdc2abfde23d7b262c15eff2d99c9888a67fa2cc6aecea15554b87`。啟動讀回已填 §11.1：INT4、131072、jobs 3、`qwen3_coder`、vLLM 0.30.0、KV 486,422（3.71x）、log sha256 `951a287474773009600641482133ad40dfd7f66275cf67657b31d15cb36ca0d7`。
- E4B r2 的 08:17:31Z 嘗試：keepalive 腳本沒有執行權限而未能啟動，session 約 08:37–08:47Z 被 idle reclaim；未看到或取回結果，標 VOID、不進分析。這是交辦方操作工具錯誤，不是模型或實驗條件差異。
- E4B r2 重發：2026-11-30 09:24:38Z 發射，L4，批次 `2026-12-01T02:37:32Z` 結束，`redo_rc=0`；結果 tarball sha256 `b5b8e78685c2cecd4235ee92b290f61ac03e81f5b365067bde5e78ceddfd3055`。讀回：模型 `gemma-4-e4b-it-qat`、`max_model_len 131072`、`max_num_seqs 16`、parser `gemma4`、vLLM 0.30.0；`GPU KV cache size: 234,994 tokens, Maximum concurrency for 131,072 tokens per request: 1.79x`；`Available KV cache memory: 3.9 GiB`；log sha256 `98ffe0d10c8142225d6c7854cabeddc07e640759efa8b136873e397168f24abf`。
- 重發起 keepalive 使用盲性版 `colab_keepalive_fetch4.sh`：狀態行只有完成組數、逾時格數與 infra_void 格數，不含通過計數；每小時打包只存、不解、不評分。09:24 重發的 launcher exec 一度因缺少執行權限失敗，keepalive 於約 09:50Z 手動接上；09:24 重發本身完成並取回。
- 每小時打包 sha 清單共 12 檔；最後一檔 `hourly_20261201T024416Z.tar.gz` 的 sha256 `c8bbabdcd461890991887b163a97b7a4838702c23995c2f7ebc48a27d3a216b9`。keepalive log 另記 `HOURLY_SNAPSHOT_FAILED 20261130T214448Z`（21:59:48Z 記錄）與 `HOURLY_SNAPSHOT_FAILED 20261130T230030Z`（23:15:30Z 記錄）；這兩次沒有對應的 sha 清單項目。
- E4B 重發用量：08:17Z VOID 嘗試前餘額 129.46、該次後 128.70，差 0.76；09:24Z 成功重發開始時 128.70，結束取回後最後餘額 88.24，成功段差 40.46。含 08:17Z VOID 嘗試合計 41.22 單位，低於 §9.4.2 的 45 單位上限；凍結地板 84.46，最後餘額高於地板 3.78。餘額讀數來自帳號預算看門記錄，精度照原記錄。

### E4B 操作性停止規則檢查（r2 重發後填）

| 批次 | 規則 | 檢查時間 UTC | 結果 | 計數 |
|---|---|---|---|---|
| E4B r2 重發 | §9.4.1(c)：依 `ended` 排序的前 30 格中 `timed_out=true` >15 格就停機回報 | `2026-11-30T11:57:03Z` | `GATE_PASS` | `0/30` |

### 11.2 各模型實際開始與結束時間（UTC；發射後填）

| 模型／批次 | 計畫機型 | 實際機型 | 開始時間 UTC | 結束時間 UTC | 發射 commit sha |
|---|---|---|---|---|---|
| 27B 完整 A+P（SUPERSEDED） | 首選 A100；22:30Z 仍配不到且 L4 KV 合格時退 L4（僅 §9.2） | A100（22:20:45Z 配到；未退 L4） | `2026-11-29T23:46:26Z` | `2026-11-29 23:5xZ（精確停止時間待交辦方補）` | `9f208c51aab2c748082436564c3fa2afe1b8551f`（當時分支 HEAD；launch meta 待核） |
| 27B A-only（初次；看門事故停止） | 首選 A100 | A100（同一台，`--reuse-session`） | `2026-11-29T23:55:35Z` | `2026-11-30T00:06:48Z`（看門事故停共用 session；精確行程終止時間待交辦方補） | `9f208c51aab2c748082436564c3fa2afe1b8551f`（當時分支 HEAD；launch meta 待核） |
| 27B A-only（重配） | 首選 A100 | A100（新 VM，2026-11-30 01:41:09Z 配到；非 reuse-session） | `2026-11-30T01:41:24Z`（01:41:09Z 配到） | `2026-11-30T05:26:52Z` | `9f3ee94f74736b568d26cc4a05981d9ec9aedb5e` |
| E4B 初次 jobs=3（VOID） | 首選 L4；退路 A100（僅 §9.2） | L4 | `2026-11-29T23:47:40Z` | 任何 cell 完成前停止；精確停止時間待交辦方補 | `9f208c51aab2c748082436564c3fa2afe1b8551f`（當時分支 HEAD；launch meta 待核） |
| E4B jobs=1 reps3 正式批（VOID） | 首選 L4；退路 A100（僅 §9.2） | L4 | `2026-11-30T00:14:30Z`（批次 id 時間） | `2026-11-30T01:37:20Z`（預算看門停；完成約 12 格未取回） | `0a48afde8082698c167a16e5f6f54f29b1fc8883`（推定當時分支 HEAD；launch meta 待核） |
| E4B r2 重發 | 首選 L4；退路 A100（僅 §9.2） | L4 | `2026-11-30T09:24:38Z` | `2026-12-01T02:37:32Z` | `46472a9f1aab72d41333b6bc5f68bf73b92f20a7` |
| 12B shard2of1（VOID，批次未開始） | 首選 L4 分片 | L4（2026-11-30 01:4xZ 配到） | 批次未開始 | 批次開始前由交辦方停掉 session | 無（沒有 `state.json`） |
| 12B | 首選 L4 分片；只開得 1 個 GPU VM 時退路 A100（僅 §9.2） | 停跑（§9.4.1：實測速度超出預算） | 不適用 | 不適用 | 不適用 |

12B 若分片，每一片各加一列（片名、實際機型、開始／結束時間、發射 commit sha），不得把不同片合填同一列；27B 若因「A100 配不到」改 L4，27B 列的實際機型與備註必須寫明改機原因與時間。

### 11.3 後填值紀錄（分段凍結；填入時間與提交 sha 必填）

| 後填值 | 值 | 填入時間 UTC | 提交 sha |
|---|---|---|---|
| 三模型共同上下文 C | `131072` | `2026-11-29T23:32:28Z` | `eb5e7c6f66362562530de6a8ea34f688ac65f46d` |
| 27B jobs | `3` | `2026-11-29T23:32:28Z` | `eb5e7c6f66362562530de6a8ea34f688ac65f46d` |
| E4B jobs | `1`（正式啟動 KV=234994；jobs 3／2 不合格，jobs 1 合格） | `2026-11-30T00:08:29Z` | `THIS_STAGE2_COMMIT` |
| 12B jobs | `1` | `2026-11-29T20:10:57Z` | `be528fd2571fdd505333f90b1dc3901537311a67` |
| 12B 分片數與片計畫 | 尚未發射；三片 L4 申請因帳號同時 GPU session 上限被拒（非 L4 缺貨）；待名額後用 `shard2of{0,1}` | `2026-11-30T00:08:29Z` | `THIS_STAGE2_COMMIT` |
| 12B 各片 VM 讀回一致性 | 不適用；12B 停跑，未發射正式片 | `2026-12-01T03:13:22Z` | `THIS_CBASELINE_COMPLETION_COMMIT` |
| 27B 改機原因／時間（若退 L4） | 未退 L4；A100 2026-11-29 22:20:45Z 配到 | `2026-11-29T23:32:28Z` | `eb5e7c6f66362562530de6a8ea34f688ac65f46d` |
| 27B 實際量化 | `RedHatAI/Qwen3.8-27B-INT4`（compressed-tensors INT4 W4A16） | `2026-11-29T17:52:31Z` | `2156363f385bf2e2d174f0f5c37bfd4ad40f812a` |
| E4B VM 讀回值 | KV=234994、131072/請求 concurrency 1.79x；log sha256 `ef487c0a…fadf3`；初次 jobs=3 批 VOID | `2026-11-30T00:08:29Z` | `THIS_STAGE2_COMMIT` |
| 12B VM 讀回值 | 不適用；12B 停跑，未發射正式片 | `2026-12-01T03:13:22Z` | `THIS_CBASELINE_COMPLETION_COMMIT` |
| 27B VM 讀回值 | 完整 A+P 啟動：KV=551958、concurrency 4.21x、log sha256 `caeed091…0bde4`；A-only 重配啟動：KV=486422、concurrency 3.71x、log sha256 `951a2874…a0d7` | `2026-12-01T03:13:22Z` | `THIS_CBASELINE_COMPLETION_COMMIT` |
| 27B 規模降級 | 第一步：27B 只跑 A；完整 A+P 批 9 格後停止，SUPERSEDED、不進分析 | `2026-11-30T00:08:29Z` | `THIS_STAGE2_COMMIT` |
| launch_batch reuse-session venv | 工具修正：重用 session 時先把舊 `/opt/redo/rc_venv` 改名保留再建新 venv；手動 mitigation `rc_venv.smoke_prev`、`rc_venv.q27b_full_prev` 照實記錄 | `2026-11-30T00:08:29Z` | `THIS_STAGE2_COMMIT` |

這張表內的數值是 §9.1 分段凍結下的規則輸出、寫死降級順序的輸出或 VM 讀回值；填入與提交不改選取規則，**不算凍結後更正**。`THIS_STAGE2_COMMIT` 是刻意符號，不是占位：git commit 雜湊包含本檔內容，無法在同一個 commit 內嵌入自己的 sha；本次收尾輸出必須印出實際 commit sha，後續發射補充引用第二段凍結時使用該實際 sha。第一段表內的 `eb5e7c6f66362562530de6a8ea34f688ac65f46d` 是由後續 commit `9f208c51aab2c748082436564c3fa2afe1b8551f` 補記的實際填值提交。 `THIS_CBASELINE_COMPLETION_COMMIT` 同理是刻意符號；本次收尾輸出必須印出實際 commit sha。

### 11.4 每小時用量紀錄欄位（非實驗消耗另列）

| 時間 UTC | 實驗 VM 消耗 | 非實驗消耗（孤兒機／配機失敗／看門誤停） | 算進 U 的累計消耗 | 備註 |
|---|---:|---:|---:|---|
| `2026-11-30T00:06:48Z` | —（事故列） | 約 2 單位 | 待每小時結算 | 預算看門把 SUPERSEDED 27B 完整批仍算作在跑；need 258 > balance 176.69 − margin 10，快照並停掉共用 A100 session；A-only 進度隨 VM 消失（停機快照在私有區） |
| `2026-11-30T08:47:42Z` | — | 0.76 | 79.54 | E4B r2 08:17Z 嘗試因 keepalive 無執行權限而 VOID；餘額 129.46→128.70，列操作工具消耗，沒有結果進分析 |
| `2026-12-01T02:48:50Z` | 40.46 | — | 120.00 | E4B r2 09:24Z 成功重發段餘額 128.70→88.24；含 08:17Z VOID 的 E4B 重發合計 41.22 ≤ 45，最後餘額高於凍結地板 84.46 多 3.78；累計消耗以 208.24 參考餘額與原記錄兩位小數計 |

非實驗消耗不算進實驗格的單位估算，但算進 U＝155。
