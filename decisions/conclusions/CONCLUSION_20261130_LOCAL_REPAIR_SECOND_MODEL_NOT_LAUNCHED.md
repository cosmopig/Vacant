# 本地修復第二模型批：未發射（冒煙兩順位皆未過）

> 決策方 vacant-hope 2026-11-30 裁決。依據：[`decisions/prereg/PREREG_20261130_LOCAL_REPAIR_SECOND_MODEL_DRAFT.md`](../prereg/PREREG_20261130_LOCAL_REPAIR_SECOND_MODEL_DRAFT.md)（凍結，`4dee4074d`）。

## 結論（決策方定稿措辭）

本機可得、符合事前規則的兩個 ≤10B 非 qwen 模型（gemma-4-e4b Q4_K_M、Llama-3.1-8B Q4_K_M）在本任務冒煙即未能產生可用初稿（整份空白比例超過門檻、沒有合格初稿），第二模型批未發射。**不能讀成「方法在第二個模型上未成立」**：方法根本沒有被執行到。已執行正式格數 0。

## 冒煙判定

- 第一順位 `google/gemma-4-e4b@q4_k_m`：[`smoke_gate_verdict_primary.json`](../../ops/redo/audit/repair_second_model_20261130/smoke_gate_verdict_primary.json)。(a)(b 實組態可見範圍)(c)(f)(g)(h)(i 逾時 0/77) 通過；(d) 無合格初稿、(e) 整份空白初稿超過 20% 未過。
- 備援 `meta-llama-3.1-8b-instruct`（Q4_K_M）：[`smoke_gate_verdict_backup.json`](../../ops/redo/audit/repair_second_model_20261130/smoke_gate_verdict_backup.json)。(i 逾時 11/74) 等通過；(d)(e) 未過。
- 兩台讀回一致：第一順位權重檔 sha256 `0ffb122c8b6921f13cbc34186e052524d0b5803b17f4867b7197a561400b3770`（5,335,291,936 bytes；LM Studio 套件大小 6,326,918,619 與預註冊相符）；備援 sha256 `f2be3e1a239c12c9f3f01a962b11fb2807f8032fdb63b0a5502ea42ddef55e44`；ctx 131072、parallel 2。

## agent 行為（只看紀錄的行為，不看答案）

兩個模型的請求都正常送達各自的 provider 並有回應。gemma-4-e4b 抓到索引頁後就停止，回頭請求使用者指示如何取得各列數據；Llama-3.1-8B 的工具呼叫網址留著未填的佔位字串（例如 `<<link name>>`）。判定為模型在本任務上的行為，不是環境錯誤。

## 驅動實作修正（發射前；修正前版本另存，私有日誌有記錄）

1. LM Studio 對第一順位只列 `google/gemma-4-e4b`、不給 GGUF 檔名，改為釘住權重檔 `gemma-4-E4B-it-Q4_K_M.gguf` 取 sha。
2. 預註冊所寫 6,326,918,619 bytes 是 LM Studio 的套件大小（權重＋視覺投影檔＋中繼資料），改為另行核對套件大小，權重檔大小另記。
3. 1004 的 ssh 預設 shell 是 cmd.exe，不會去掉單引號；取 sha 的檔名改用雙引號。

## 不做的事

不事後擴充候選（決策方：看了冒煙結果再挑違反事前規則）；不改用超出規則的 gemma-4-12b。兩台已換回 `qwen/qwen3.5-9b`（ctx 262144、parallel 2）。
