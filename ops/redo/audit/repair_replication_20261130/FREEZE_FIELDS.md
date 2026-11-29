# 獨立複製批 freeze.json 欄位說明

狀態：本目錄目前只放凍結紀錄的產生腳本與本欄位說明；`freeze.json` 由交辦方在決策方凍結時執行 `build_freeze.py` 產生。本文不是凍結紀錄本身。

## 執行方式

```sh
python3 ops/redo/audit/repair_replication_20261130/build_freeze.py \
  --materials-manifest "$REPLICATION_MATERIALS_MANIFEST" \
  --exclusion-summary "$REPLICATION_EXCLUSION_SUMMARY" \
  --model-readback "$REPLICATION_MODEL_READBACK_JSON" \
  --frozen-utc "<凍結時刻>"
```

私密檔案位置只存在交辦方環境變數或發射紀錄；腳本只把內容 sha256 與必要計數寫進 `freeze.json`，不寫路徑。

## 輸入

- `--materials-manifest`：本批 finalize 後的教材 manifest。只記 `materials_manifest_sha256`。
- `--exclusion-summary`：本批排除摘要 JSON。只記檔案 sha256，以及若欄位存在則照抄 `schema`、`excluded_count`、`source_manifest_count`、`excluded_titles_sha256`。
- `--model-readback`：JSON，頂層只能有 `hosts`；`hosts` 必須恰好有 `1003` 與 `1004`，每台恰好四欄：
  - `model` 字串
  - `ctx` 整數
  - `parallel` 整數
  - `engine` 字串
- `--frozen-utc`：交辦方在凍結當下填入的時刻字串。腳本不自行取時鐘，避免時間來源不明。

## 輸出欄位

- `schema`：固定為 `vacant.prereg_freeze/1`，沿用正式批凍結紀錄格式。
- `frozen_utc`：來自 `--frozen-utc`。
- `note`：凍結說明；不得含私密路徑。
- `files`：repo 內凍結相關檔案路徑到 sha256 的表。包含複製批預註冊、pilot 附註、分析程式、評分器與規則、教材／wave 產生器、洩漏檢查程式、成本欄位程式、抓取與排除程式、正式批沿用 B_cap／修復路徑／冒煙輸入／排除摘要、runner 與 feedback 程式、本產生腳本與本欄位說明。
- `inputs`：私密輸入資料的公開可稽核摘要，只有 sha256 與計數欄位。
- `model_readback.expected`：固定期望值 `model=qwen/qwen3.5-9b`、`ctx=262144`、`parallel=2`、`engine=cuda12-avx2@2.73.0`。
- `model_readback.hosts`：兩台實際讀回值。
- `model_readback.matches_formal_batch`：兩台四欄是否全部等於期望值。
- `model_readback.mismatches`：若有差異，列出 host、欄位、期望值與實際值。

## fail-closed 規則

任一台任一模型讀回欄位與 `expected` 不同時，腳本不寫 `freeze.json`，以非零狀態結束並印出 mismatch；交辦方必須停下回報，不得發射。repo 內凍結檔缺失、三個輸入檔缺失或 JSON 形狀不符同樣非零結束。
