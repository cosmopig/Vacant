# 第二模型 27B 補充批 凍結後註記 01：推測解碼、引擎錯誤與執行紀錄補記

- 寫於 2026-12-03 01:00Z 前後。全批已於 00:44:55Z 跑完，凍結分析已於 00:44:59Z 提交（e645e0a5f）。
- 寫這份註記時已經看過分析結果。本註記只補紀錄與揭露，不改凍結原文、不重跑、不改判定。
- 起因：pilot W 的獨立查證發現，同一個 27B 在 pilot W 門檻批的回應帶 `stats.accepted_draft_tokens_count`，因此回頭查本批。

## 1. 推測解碼（模型內建 MTP）

- **證據：**
  - 1003 上的 GGUF（`Qwen3.8-27B-Q4_K_M.gguf`，sha256 e00082f7…e520）的中繼資料有 `qwen35.nextn_predict_layers` 鍵，也含 `blk.64.nextn.*` 張量（eh_proj、enorm、hnorm、shared_head_norm）。也就是說，模型本身帶一層多 token 預測頭（MTP）。
  - 9B 的 GGUF（`Qwen3.5-9B-Q4_K_M.gguf`）沒有這個鍵，也沒有這些張量。
- **設定原文：**
  - LM Studio 每模型載入設定 `qwen/qwen3.8-27b.json` 只有五個鍵：offloadRatio、contextLength、flashAttention、k/vCacheQuantizationType。沒有任何 draft 或推測解碼相關的鍵。
  - `lms ps` 只列出一個模型，沒有另外載入的小模型。
  - 所用引擎是 `llama.cpp-win-x86_64-nvidia-cuda12-avx2@2.73.0`；`backend-preferences-v1.json` 的修改時間是 1003 本機時間 2026-11-14，選定時間應不晚於此。
  - 推斷：這個引擎看到 GGUF 帶 MTP 頭，就自動用它做推測解碼。不需要另外的 draft 模型，也沒有對應的使用者設定。
- **本批有沒有開：**
  - 本批的紀錄裡沒有 draft token 數。pi 的 session 檔不保留 LM Studio 回應的 `stats` 欄位；串流回應的伺服器日誌也沒有。
  - 全批結束後，對**同一份、未重新載入**的載入狀態（`lms ps`：ctx 131072、parallel 2）送了一則與題目無關的短提示（00:47Z）。回應帶 `stats`：total_draft 57、accepted 51、rejected 6。
  - 本批從健檢到結束，模型都沒有重新載入。因此判斷本批全程開著 MTP 推測解碼。
  - 健檢紀錄（health_c2.json）沒有記到這件事。
- **是否改變取樣分佈：不確定。**
  - 推測解碼若用標準的「以目標模型逐位取樣再比對」做法，理論上不改變輸出分佈。
  - 我們沒有查證 LM Studio 這個版本的實作細節。
  - 同一個 seed 下，開與不開的實際輸出序列可能不同。
- **影響範圍：**
  - 這是 27B 這份 GGUF 的環境特性。9B 批（原批與複現批）不受影響。
  - 這也是本批結果不能和 9B 批的絕對數字互比的另一個理由。

## 2. 本批期間的引擎錯誤（照實列出，不改判定）

以下從各 agent run 的 `run.json` 與 session 檔機械統計，只看錯誤訊息與旗標，不看答案。

- **呼叫錯誤合計 73 次（agent 會重試）：**
  - 串流中斷（`terminated`）70 次。
  - 引擎 500 錯誤 3 次，全在 set_53 的共享初稿（c0）：
    - r1：推測解碼錯誤 1 次（`speculative batch index 2 is not inside the current sub-batch [0, 2)`），1003 本機時間 05:58:58，也就是 12/2 21:58:58Z；
    - r1、r2：`Context size has been exceeded.` 各 1 次。
- **各 run 的錯誤次數：**

  | run | 有錯誤的 run 數 | 錯誤次數 |
  |---|---|---|
  | c0 | 53 | 64 |
  | F | 7 | 7 |
  | L | 2 | 2 |
  | R | 0 | 0 |
  | TB | 0 | 0 |

- **set_53 r1** 的 c0 最後以 `terminated` 結束，共享初稿整份空白。分析把它照預註冊規則計入（不是 infra void）。
- **上下文超量的兩種算法：**
  - 冒煙門檻用的定義是：每個 session 的 input+cacheRead+cacheWrite 最大值 ≥ 載入 ctx（131072）。照這個定義，本批是 0 次；各臂最大值為 c0 79,231、R 23,495、F 21,065、TB 17,097、L 12,320。
  - 引擎自己回報「Context size has been exceeded」2 次。可能的原因是 parallel 2 時每個請求實際可用的上下文小於 131072（例如每槽 65,536），但沒有查證。兩個數字並列。

## 3. 逾時與整份空白初稿（分臂）

- **逾時：**
  - 單一 agent run 達 600 秒的只有 1 次，是 set_25 r1 的 c0（600.21 秒）。
  - F、L、R、TB 都是 0 次。
- **整份空白（凍結分析的逐格紀錄，filled_lines=0）：**
  - 臂 A（原樣保留共享初稿）3 格：set_25 r1（就是上面那次逾時）、set_53 r1（就是上面的引擎錯誤）、set_38 r2。
  - 臂 L 1 格、臂 S 1 格，都是 set_38 r2。
  - 臂 F、R 都是 0 格。

## 4. 執行紀錄補記（事後補記，2026-12-03）

- **執行器版本已記錄：** 每個 root 的 `RUN.json` 都記了執行時的 HEAD（第 1 批 eafb9790a）、執行器 sha256（1737379e…41f9ab）與計畫 sha256。
- **驅動 sha 原本沒記：** 驅動程式不在 repo 內，紀錄裡也沒有它的 sha，以下事後補記：
  - stage2 驅動 `stage2_freeze_waves.py` sha256 6c9c754898dda59a29798df0d828a5316e7f99e77285d1e5817cf9387dadb2e6
  - stage1 健檢與冒煙驅動 `stage1_health_smoke.py` sha256 c9b8645a839aebdede98798143e7288761e8fe610da77ddd6e06ac3198ca7962
  - 分析提交當下的 HEAD：e645e0a5fb38e10c66c602cfeeda1eee76b22008
- **實際主機：** 16 個 root 全部在 1003 執行，原因是 1004 一直沒有加入（confirm4 尚未跑完）。
  - 其中標記 1004 的 8 個 root 改用指向 1003 的 provider 計畫（`ops/d2/plans/second_model_27b_redirect/`），各 wave 的 `wave*_launch_redirect.json` 記有 `actual_host: "1003"`。
  - 凍結分析的 `inputs.roots[].host` 欄位是 root 的標籤，不是實際主機。
- **路徑更正：** `results/formal_analysis.log` 原本寫了本機絕對路徑，本次提交改成 repo 相對路徑，內容其他部分不變。原檔留在 e645e0a5f。
