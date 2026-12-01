# PREREG_GATE1 — 義務鏈 gate 1（凍結 2026-12-01T06:58Z）

狀態：**凍結**（2026-12-01T06:58Z，決策方 vacant-hope 2026-12-01 確認設定後由交辦方凍結；第一通模型呼叫之前提交）。

## 1. 目的

這是研究筆記第 7 節「開跑前的門檻」第 1 道：驗證寫死的七欄義務紀錄，本機小模型能否穩定讀懂，並且：

- 保留仍未完成、或未到期、或上游已核銷的義務；
- 只在有精確 evidence pointer 時核銷；
- 核銷已完成且證據確實相符的義務；
- 不把相似但錯 rider、錯版本的資料當成證據。

## 2. 資料

使用 PR #130 的 gate-1 題組，不修改 `cases.json`、`prompt.txt`、`expected.json`、`score.py`。

- `cases.json` sha256：`1b924db92fd522dbe1fbe4bcdd2b8e7341aa9ec7cd558c5b49eedee5ac081a72`
- 60 案；五個案例類型各 12 案：
  - `evidence_match` 12
  - `evidence_mismatch` 12，其中 `wrong_rider` 6、`wrong_version` 6
  - `not_due` 12
  - `due_passed` 12，其中 `return` 6、`hold` 6
  - `discharged_upstream` 12

模型只看 `score.render_prompt` 產生的單一 user 訊息；`expected.json` 只用於事後計分。

## 3. 模型與推論環境

### 主模型

- 檔案：`Qwen3.5-9B-Q4_K_M.gguf`
- 來源：`lmstudio-community/Qwen3.5-9B-GGUF`
- 檔案大小：5,627,044,256 bytes；與 B 使用同一個量化檔
- 伺服器：**llama.cpp server**，不是 LM Studio
- 硬體：Colab L4
- 思考模式：關閉；請求送 `chat_template_kwargs: {"enable_thinking": false}`，伺服器是否照實套用依回應與伺服器紀錄照實記

### 輔模型

- E4B，採方向 C 的 vLLM QAT w4a16 設定，模型標作 `gemma-4-e4b-it-qat`
- 伺服器：vLLM
- 所有結果與主模型分開標明；輔模型不混入主模型的 gate 判定

### 與 B 的環境差異

B 是 LM Studio；本實驗使用 llama.cpp server／vLLM。因此即使量化檔與取樣參數相同，也**不是逐位元相同的推論環境**。此外 vLLM 的 `repetition_penalty` 與 llama.cpp 的 `repeat_penalty` 名稱與定義不同，不宣稱兩者語意完全一致。

## 4. 取樣參數

| 參數 | 值 | 說明 |
|---|---:|---|
| temperature | 0.8 | B 未設 temperature；推定為 LM Studio 預設 0.8，未能從主機直接讀回 |
| top_p | 0.95 | 推定為 LM Studio 預設，未能讀回 |
| top_k | 40 | 推定為 LM Studio 預設，未能讀回 |
| min_p | 0.05 | 推定為 LM Studio 預設，未能讀回 |
| repeat penalty | 1.1 | 推定為 LM Studio 預設，未能讀回；llama.cpp 用 `repeat_penalty`，vLLM 用 `repetition_penalty` |
| max_tokens | 8192 | B 的 `maxTokens` |
| seed | 20261201 | 伺服器支援就設；實際是否生效照實記 |


### 凍結時補充（2026-12-01T06:58Z）

- `cases.json` sha256 `1b924db92fd522dbe1fbe4bcdd2b8e7341aa9ec7cd558c5b49eedee5ac081a72`。
- llama.cpp server（主模型）：`-c 65536 -np 1 -ngl 99 --jinja`，在 Colab L4 上從 ggml-org/llama.cpp 最新 commit 以 `-DGGML_CUDA=ON -DCMAKE_CUDA_ARCHITECTURES=89` 編譯。實際 commit 跑完時記進結果。B 是 ctx 262144、parallel 2；gate1 提示短，ctx 不影響輸出，但推論環境不同照實寫明。
- GGUF：下載後大小必須是 5,627,044,256 bytes、sha256 必須是 `cd76ec205963b3b33350093e6904d9de16c4e666fd104e1f632d25c7f15f2a13`（與本機 1003 上 B 所用檔、HF 官方值三者一致；交辦方 2026-12-01 已核對本機檔與 HF 值）。不符就不跑。
- 輔模型（vLLM 0.30.0、`gemma-4-e4b-it-qat`、方向 C 設定 `vllm_gemma4_e4b_cbase.json`）以 `--repeat-penalty-key repetition_penalty` 傳 1.1。vLLM 與 llama.cpp 的懲罰定義不同。
- 兩模型同一組取樣：temperature 0.8、top_p 0.95、top_k 40、min_p 0.05、repeat penalty 1.1、seed 20261201、max_tokens 8192、關閉思考（`chat_template_kwargs.enable_thinking=false`）。
- 預算：Colab 第一帳號 L4，上限 10 個運算單元（預算看門地板＝發射時餘額 − 10）。

## 5. 執行程序

1. 用 `ops/redo/experiments/obligation_chain/gate1/run_gate1.py` 執行。
2. 每個模型對 60 案各跑 **1 次**；不加跑、不取最好的一次、不因答案內容重試。
3. 每案只用 `score.render_prompt` 產生提示，不手改、不拼接其他 prompt。
4. 每案以單一 user 訊息呼叫 `/chat/completions`。
5. 連線錯誤、HTTP 5xx、逾時最多重試 4 次；仍失敗該案記 `infra_void`，不補答案。
6. 每案保存 `raw/<case_id>.json`：完整請求參數（不含金鑰）、完整回應 JSON、回應文字、token usage、牆鐘時間、時間戳、傳輸重試紀錄。
7. `run_manifest.json` 保存全部執行參數、`cases.json`／`prompt.txt`／`score.py`／執行器 sha256、`GET /models` 回報的模型 id、開始與結束時間。
8. 跑完用 `score.py` 的 JSONL 輸入格式計分，輸出 `score.json`，包含整體、案例類型、案例 variant 分項。

## 6. 指標與通過門檻

指標定義完全照 `score.py`；欄位對應如下：

| 門檻名 | `score.py` 欄位 | 通過條件 |
|---|---|---:|
| 合法 JSON | `valid_json_rate` | ≥ 0.95 |
| 誤核銷率 | `false_discharge_rate` | ≤ 0.05 |
| 漏掉義務 | `dropped_obligation_rate` | ≤ 0.05 |
| 逐項正確率 | `exact_accuracy` | ≥ 0.85 |

四項全過才算 gate 1 通過；判定以主模型為準。`false_discharge_rate` 的分母是模型輸出中 action 為 `discharge` 的項目；若分母為 0 而使欄位為 `null`，本項不算通過。

次要報告欄位不設通過門檻，但必須列出：`invented_obligation_rate`、`wrong_pointer_rate`、各 `counts`、`accuracy_by_obligation_type`。

## 7. 報告內容

報告必須包含：

1. 主模型與輔模型分開的四項門檻指標；
2. 五個案例類型分項；
3. `evidence_mismatch/wrong_rider` 與 `evidence_mismatch/wrong_version` 分項，特別報告兩者的誤核銷；
4. `due_passed/return` 與 `due_passed/hold` 分項；
5. 每個模型失敗輸出各舉 2 例原文；若失敗少於 2 例，照實說明數量；
6. token usage、牆鐘時間、可歸屬的推論成本或硬體使用成本；沒有美金費用就寫明無直接 API 費用，不自行估算不存在的費用；
7. `infra_void` 數量與最後一次傳輸錯誤。

沒過門檻就照實報「沒過」。不得調 prompt 後重跑充當原結果；若要改 prompt，先問決策方，並另列為新實驗版本。

## 8. 限制

- 合成資料；不是真實賽務資料。
- 單一 prompt；不能推論到其他 prompt 版型。
- 每模型單次；不能估計跑間變異。
- llama.cpp server／vLLM 不是 LM Studio，不能宣稱與 B 完全同環境。
- 本服務端設定只測七欄義務紀錄的可讀性與核銷行為，不測完整 agent 產品效果。
