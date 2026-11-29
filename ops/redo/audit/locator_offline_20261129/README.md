# 離線判別程式：框架定位片段的驗收範圍（2026-11-29）

本目錄是 `ops/redo/analysis/locator_offline.py` 的使用說明。程式是離線分析：不呼叫任何模型、不需要網路、不寫入實驗 root。此處**沒有真實資料結果**；本機沒有私有題庫與實驗 root，真實數字無法計算。

## 用法

```bash
.venv/bin/python ops/redo/analysis/locator_offline.py \
  --root /path/to/expTc_drafts_q9_1003 \
  --root /path/to/expTc_drafts_q9_1004 \
  --out /path/to/locator_offline_out \
  --windows 120,250,500
```

- `--root` 可重複；每個 root 是一個已跑完的 Experiment T root。
- `--windows` 預設 `120,250,500`；`250` 是主讀法。
- `--scorer-version` 預設 `v2`，與既有確認批分辨力稽核同口徑；若要依正式批草稿的主評分器另算，可加 `--scorer-version v2.1`。
- 行鍵 HMAC 的鹽沿用 `ops/redo/analysis/audit_key.py` 的既有稽核金鑰檔做法；金鑰不進 repo、不進輸出。
- 程式只讀 root、教材 manifest、`RUN.json` 內嵌 plan、c0 報告、旗標 JSON、凍結頁與 c0 snapshot 的出口紀錄 blob。

輸出檔：

| 檔案 | 內容 |
|---|---|
| `locator_offline.json` | 全部聚合表、錯型表、完整性計數與機械判讀 |
| `summary.csv` | 每個 scope × 判定的 TP／FN／FP／TN、Recall、Precision、正確行誤擋率、not_locatable 比率與 95% 區間 |
| `error_types.csv` | 錯型 × 判定交叉表 |
| `rows.jsonl` | 每行一筆 row-level 類別資料；行身分只有加鹽 HMAC 行鍵 |
| `interpretation.txt` | 機械判讀：`GO`、`NO-GO`、`UNDETERMINED` 或 `NO_DATA` |

輸出只含計數、比率、組別代號、欄位類型、判定類別與加鹽雜湊行鍵；不輸出頁面文字、答案值、交付值、條目名稱、URL 或私有路徑。

## 分析單位與分母

- 只分析共享初稿 `c0/report.md` 的**已填行**。
- 正類（錯行）：`scorer_v2` verdict 為 `wrong` 或 `wrong_incomplete`。
- 負類（正確行）：verdict 為 `correct`。
- `parse_error`、空白行、無法評分行分別計數，不進 TP／FN／FP／TN 分母。
- 定位不到的行記 `not_locatable`、單獨計數；不當成通過，也不進 TP／FN／FP／TN。not_locatable 比率的分母是同一組內 `correct + wrong + wrong_incomplete` 行數。
- TP／FN／FP／TN 只在可判定行上計算；Recall、Precision、正確行誤擋率附 Clopper–Pearson 精確二項式 95% 區間。

## 判定的機械定義

`flagged` 表示判定器認為該行需要退回；`clear` 表示值在對應範圍內有出處；`not_locatable` 表示範圍本身無法定位。

1. **NAIVE_ANY**（現行 D3）：交付值先在任一已抓頁面原文／純文字中 literal 比對；未命中時，值與頁面純文字兩邊套用 B24 封閉正規化（去 `*`、去反引號、去括號內外緊鄰空白）後再比。任何已抓頁命中 ⇒ `clear`，否則 ⇒ `flagged`。
2. **SCOPED_SNIPPET_W120／W250／W500**：只取標籤定位片段（不用交付值定位）。片段規則呼叫既有 `extract_evidence_snippets(..., value=None)`：依列標籤 needles 找第一個命中點，取命中點前後各 W 字元。值不在片段內 ⇒ `flagged`。足球 `apps (goals)` 成對整數要求交付值前兩個整數都作為獨立數字 token 出現在片段內；只有一半或嵌在較大數字內都不算。
3. **SCOPED_ROW**：用標準函式庫解析凍結頁 HTML 的 `<tr>/<td>/<th>`。在所有已抓頁表格列中，以「命中的列標籤 needle 長度總和」選最高分的一列；最高分並列多列、無命中或 HTML 無法解析 ⇒ `not_locatable`。值不在選中的同一表格列內 ⇒ `flagged`。成對整數規則同上。
4. **STRUCT_OR_NOT_SCOPED_SNIPPET_W\***：`check_claim_structure` 的結構檢查為真，或值不在標籤定位片段內 ⇒ `flagged`。
5. **STRUCT_OR_NOT_SCOPED_ROW**：結構檢查為真，或值不在同一表格列內 ⇒ `flagged`。
6. **STRUCT_OR_NOT_NAIVE_ANY**：結構檢查為真，或現行 D3 找不到值 ⇒ `flagged`。這是已填行上的現行組合判定器對照（空白行的 D1 不適用，因為本分析只評已填行）。

## 錯型的機械分類

只對 `wrong`／`wrong_incomplete` 行分類；規則依序套用，第一個符合者為類別：

1. **incomplete**：verdict 是 `wrong_incomplete`。
2. **other_entry**：交付值完整出現在某個已抓頁面的同一表格列（無表格列時退為頁面純文字），且該頁主 `<h1>` 不是此 claim 的條目；若無 `<h1>`，則要求條目文字不出現在該頁純文字中。
3. **same_page_wrong_row**：目標列可定位，且交付值完整出現在同一頁的另一個表格列。
4. **substring_coincidence**：NAIVE_ANY 命中，但交付值在任何已抓頁都不是完整獨立值；這對應 B24 子字串假象。
5. **other**：以上皆非。

這些類別是機械量具分類，不宣稱一定等同模型實際抄寫路徑。

## 循環論證檢查

- 既有定位器的標籤 needles 只由 claim label 產生：`ops/d2/expT_feedback.py` 2157–2181 行。
- 既有片段定位器的第一錨點是 label anchor：`ops/d2/expT_feedback.py` 2201–2249 行；實體字串只用來排序頁面（2217–2227 行），不是答案鍵或交付值。
- 同一函式確實有可选的第二錨點，會用交付值定位：`ops/d2/expT_feedback.py` 2285–2322 行。離線程式**不使用**這個錨點：`ops/redo/analysis/locator_offline.py` 385 行明確呼叫 `extract_evidence_snippets(..., value=None, ...)`。
- SCOPED_ROW 的定位也只讀 label needles：`ops/redo/analysis/locator_offline.py` 214–230 行。
- 答案鍵只用於事後評分（區分 correct／wrong），不用來定位片段或表格列；交付值只用來評估它是否落在已定位範圍內，不用來選片段或列。
- 結論：本程式評估的 SCOPED_SNIPPET 是「標籤定位片段」，沒有把答案鍵或交付值送回定位器，未發現循環使用。

## 事前寫死的判讀規則

程式在有資料時對主機 1004 的足球組機械印出判讀；若輸入沒有 1004，則用輸入中有足球行的第一台主機並在 JSON 記下實際 host。

- **GO**：SCOPED_SNIPPET（單獨或 ∨ 結構檢查，W=250）抓到 ≥70% 錯行、對正確行誤擋 ≤5%、not_locatable ≤10%，且現行判定器漏掉的 9 行「同頁錯列／別的條目」至少抓到 5 行。
- **NO-GO**：正確行誤擋 >15%；或 Recall 低於現行組合判定器的 92.4%，且相對 `STRUCT_OR_NOT_NAIVE_ANY` 沒有新抓到任何錯行。
- 其餘：**UNDETERMINED**。無足球資料：**NO_DATA**。

9 行參照漏標的組別代號寫死在程式 `REFERENCE_ROW_OR_ENTRY_MISSES`；輸出只記抓到幾行，不輸出它們的值或條目。

## root 目錄結構假設（由 `ops/d2/run_expT.py` 讀出）

1. root 有 `RUN.json`，且內嵌 `plan_body`：`run_expT.py` 2361–2378 行。
2. 每格在 `cells/<set_id>/r<rep>/c0`：`run_expT.py` 793–795 行。
3. 凍結頁在 `c0/site_frozen/`，雜湊清單在 `c0/site_snapshot_sha256.json`：`run_expT.py` 712–734 行。
4. c0 報告寫到 `c0/report.md`，旗標寫到 `c0/flags.json`：`run_expT.py` 816–822 行；確認批另由重標流程產生 `flags_v2.json`，程式优先讀它。
5. c0 snapshot 複製 `ws/` 與 `vh/`：`run_expT.py` 823–828 行；程式只用它讀出口紀錄 blob 作為凍結頁缺檔時的 fallback。
6. `done.json` 記 `fetched_urls`：`run_expT.py` 829–837 行；若旗標 JSON 沒有 `fetched_urls`，程式改用此欄。
7. URL path 以凍結站相對路徑對應（例如 `/p1.html` → `site_frozen/p1.html`），與既有 `load_frozen_fetched_pages` 的轉法一致。

疑問／限制清單：

- 主機編號由 root 名稱或 provider/model/name 中的 `1003`／`1004` 推斷；兩者都沒有時記 `unknown`。
- 若確認批之外的 root 沒有 `flags_v2.json`，程式讀 `flags.json`；兩者都只用作 fetched URL 來源，NAIVE_ANY 仍由本程式重算。
- 若凍結頁路徑缺失但 snapshot 的出口 blob 存在，會用 blob；兩者都缺時該頁不進分析，完整性計數會增加。
- 舊教材若沒有 structured answer，只有 `N (M)` 字串的足球成對整數可轉換；其他欄位記 `unscorable`，不硬猜。
- SCOPED_ROW 的最高分列選擇是機械近似；HTML 表格不是生涯表或資訊盒形狀時，not_locatable 可能升高。
- 本機沒有真實 root，所以沒有真實輸出；請在本機用上面的指令對實際 root 跑。

## 已執行的驗收

在本 repo checkout 執行：

```bash
.venv/bin/python -m pytest tests/test_locator_offline.py -q
# 10 passed

.venv/bin/python -m pytest tests/test_local_repair.py tests/test_locator_offline.py -q
# 17 passed
```

測試全部使用合成頁面與合成報告，不含真實題庫內容。
