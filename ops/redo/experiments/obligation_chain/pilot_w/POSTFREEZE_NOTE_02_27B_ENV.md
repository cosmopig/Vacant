# pilot W 凍結後註記 02：9B 未過門檻批，改測 27B；27B 的環境實測

- 性質：照預註冊 §3 的順序（9B 不過關改測 27B）與 §4「換模型時照同一程序重量並補註記」。不改預註冊、提示、執行器或判分。
- 9B 門檻批（原規則）：不符資格，72 份全部無法解析（回覆缺外層 `evidence`；見補充 01）。
- 27B 環境實測（2026-12-02，1003，用凍結 commit 的 `prep` 程序）：
  - LM Studio 0.4.24.0；引擎 llama.cpp-win-x86_64-nvidia-cuda12-avx2@2.73.0；載入 `qwen/qwen3.8-27b`，ctx 32768、parallel 1、GPU 全部卸載；GPU 上只有這一個模型。
  - 機器上的 GGUF sha256 `e00082f7…e520`，與預註冊 §4 相同。
  - 參數探測六項全部「生效」（同 seed 逐字相同、temperature、top_k、max_tokens 截斷、思考關閉、模型 id），沒有被拒的鍵。
  - 長輸出 3 通各 6,502 token、finish_reason＝stop、最長 112.1 秒（建議值 225 秒）。凍結的單通逾時 300 秒 ≥ 兩倍，照用。
  - 紀錄在本機 `~/dev/ops/redo_runs/pilot_w_20261202/env_qwen_qwen3_8-27b/`（不進 git，附 SHA256SUMS）。
- 27B 門檻批用凍結 commit `f8bae98f7` 原樣匯出的程式執行（`hashes.py --check` 通過，執行器 sha256 `d2ad1225…` 與凍結雜湊表相同），照原規則判定。
