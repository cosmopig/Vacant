# 列定位判定器 M2 事後描述性分析規則 v1（2026-11-30，結果計算前凍結）

**這是事後描述性分析；只涵蓋單一任務族；不做檢定；不寫勝過／不如；上限估計不是實測。**
本分析離線執行，不用 GPU、不呼叫模型、不連網、不重跑任何格，也不修改 runner、正式分析程式、評分器或定位器本體。

## 1. 目的與輸入邊界

目的：在已完成的正式批與複製批上，重算「M1 原本漏掉的錯行」中，有多少會被一個離線列定位條件額外標出；同時計算它對正確行新增的誤標與解析不到列的數量。兩批分開報告，不合併。

允許輸入只有：

1. 正式批 wave roots：`repairformal_w01`–`w08`、兩台主機，共 16 個 root；final materials manifest 一份。
2. 複製批 wave roots：複製批 root 目錄下同名 `repairformal_w01`–`w08`、兩台主機，共 16 個 root；final materials manifest 一份。
3. 每格只讀：`c0/report.md`、`c0/flags.json`、`c0/site_frozen/`、`c0/snapshot/` 內出口紀錄，以及 `L/cell.json` 的 `c0_flagged_ids` 與第一輪 trigger 完整性欄位。
4. final materials manifest 只供正式分析程式既有的 claim 結構、答案物件與評分定義使用。

私有絕對路徑只從執行命令列传入，不寫入 repo。公開輸出只含計數與比例；不含答案值、實體名、頁名、題目文字或私有路徑。私有逐行明細不含答案值、實體名、頁名或題目文字；repo 只記其 SHA-256 與 bytes。

## 2. 凍結的 SCOPED_ROW 來源與執行時覆寫

SCOPED_ROW 使用 `devin/locator-offline` 分支 commit `53ae85a5679f7003424f120d756890158b51e7d6` 的 `ops/redo/analysis/locator_offline.py`，原檔 SHA-256 為 `0a0e2dc1fef2bb84e099dbc7872ef9887a5778a785de1cc8a6d2fa0fe3da0890`。本目錄的 `locator_offline_53ae85a.py` 只在檔頭加四行來源註記；第五行起的本體逐位元不變。

該檔本體不改。因其原本為另一批資料寫成，執行時只作下列覆寫或旁路，不修改本體：

1. `REPO`：複製後檔案深度改變，原模組層級常數會解析到錯誤位置；`m2.py` 在匯入前先插入正確 repo、`ops/d2`、`ops/redo/repair_materials`、`ops/redo/analysis` 到 `sys.path`，匯入後再把模組物件的 `REPO` 執行時設回真正 repo root。真正分析只呼叫純函式，不呼叫依賴該常數的 pilot／confirmation 載入函式。
2. `CONF_HOST_ROOTS`、`RUN2C_HOST_ROOTS`：不用；批次 root 由本分析命令列指定。
3. `RUN2C_MATERIALS`：不用；manifest 由本分析命令列指定。
4. `RUN2C_ARMS`：不用；本分析不讀最終臂報告，只讀 `L/cell.json` 的旗標欄位。
5. `WINDOWS` 與所有 snippet 判定期：不用；只呼叫 `load_page_bundle`、`label_matching_rows`、`scoped_row_outcome` 及其純輔助函式。
6. `SCORER_CONFIRM`、`SCORER_RUN2C`：不用來選評分器；評分器固定由 `formal_analysis.PRIMARY_SCORER`（v2.1）決定。
7. `DEFAULT_OUT`：不用；輸出位置由本分析命令列指定。
8. `load_pilot_field_specs`、`known_miss_categories`、confirmation/run2c 整批掃描函式與 CLI：不呼叫。

## 3. 頁池定義

逐格頁池照凍結 locator 的 run2c 讀法：

1. 主來源是該格 `c0/flags.json` 的 `fetched_urls`。
2. 若此清單為空，且 `c0/snapshot/vh`＋`c0/snapshot/ws` 能用既有 `expT_feedback.open_recorder` 開啟，才用 `expT_feedback.egress_fetched_urls(rec)` 補齊。
3. `load_page_bundle` 原樣決定每個 URL 的內容：先查 `c0/site_frozen/` 對應平面路徑；缺檔時才用同一 c0 snapshot 出口紀錄中非 TLS `source_fetch` blob 作 fallback。兩者都沒有則該頁不進頁池。
4. 不讀 `c0/done.json`；尤其不用它的 URL 清單補頁池。

## 4. 判定、評分與 M2 合成

判定與評分重用 `ops/redo/analysis/formal_analysis.py` 的偵測表定義，不改該檔：

- 輸入檔：`c0/report.md`、`c0/flags.json`、`L/cell.json`。
- join key：`(set, rep, claim_id)`。
- M1：claim id 是否屬於 `L/cell.json:c0_flagged_ids`。
- verdict：同一 c0 行用評分器 v2.1 的結果；`wrong` 與 `wrong_incomplete` 是錯行，`correct` 是正確行；空白與 `parse_error` 分開計數，不進錯行／正確行分母。
- D1/D2/D3 與第一輪 trigger 的一致性只用 `formal_analysis.detector_rows` 重算作完整性計數，不改寫任何旗標。

凍結 locator 的三值結果是：`FAIL`＝列可定位且交付值不在該列，視為 SCOPED_ROW 陽性；`PASS`＝列可定位且交付值在該列，視為陰性；`UNKNOWN`＝`not_locatable`，不加旗。

M2 的機械合成只有一條：

```text
M2_flag = M1_flag OR (SCOPED_ROW outcome == FAIL)
```

`not_locatable` 不視為旗標，也不視為通過；另列計數與原因。

## 5. 要重算與確認的基本帳

兩批各自計算：

1. 錯行總數、正確行總數、空白行數、parse-error 行數。
2. M1 標出的錯行數與 M1 漏掉的錯行數。正式批預期重算為 20 行，複製批預期重算為 19 行；若不同，如實報重算值，不把它當作規則變更。
3. M1 漏掉的錯行中，SCOPED_ROW 為 `FAIL` 的行數；這就是 M2 新標出的錯行。
4. 正確行中，原本未被 M1 標、但 SCOPED_ROW 為 `FAIL` 的行數；這就是 M2 新增旗標落在正確行的誤標。
5. 所有 correct／wrong／wrong_incomplete 行中，`not_locatable` 的總數與原因，並按 correct／wrong 分開列。原因分類為：
   - `no_fetched_urls`：頁池 URL 清單為空；
   - `no_loadable_fetched_pages`：有 URL 但凍結站與出口 fallback 都載不到頁；
   - `no_table_rows_in_fetched_pages`：載到頁但解析不到表格列；
   - `no_label_matching_row`：有表格列但沒有 label 對應列；
   - `ambiguous_label_rows`：label 對應到多個不同內容的列。

## 6. M2 仍未標出的錯行：逐行形狀分類

只對 verdict 為 `wrong` 或 `wrong_incomplete` 且 `M2_flag=false` 的行分類；每行恰好給一個主類別。所有分類都是機械形狀，不宣稱證明模型實際抄寫路徑。主類別依下列優先序套用：

1. `format_equivalent_scorer_rejected`：交付字串是明確寫出 apps／appearances 與 goals 的兩整數形式，兩個整數依序等於答案鍵，但 v2.1 仍判 `wrong` 或 `wrong_incomplete`。這只涵蓋此封閉表面形式，不做一般語義等價判斷。
2. `answer_key_page_version_mismatch`：label 對應列可依凍結 locator 唯一定位，該列第三、四欄是有效 apps/goals 配對，但該配對不同於答案鍵。也就是已抓頁面的對應列帶的版本值與答案鍵不同。
3. `correct_value_not_in_fetched_pages`：答案鍵的 apps/goals 配對沒有出現在任何已抓頁表格列的第三、四欄位置。第三、四欄以外的數字不算。
4. `same_row_other_column`：SCOPED_ROW 為 `PASS`，但交付配對不是 label 對應列第三、四欄的配對；即交付值的兩個整數作為獨立 token 出現在正確列文字中，卻不是該列 apps/goals 欄位值（例如來自同列其他欄或順序錯置）。
5. `row_not_locatable_no_label_row`：SCOPED_ROW 因沒有 label 對應列而是 `UNKNOWN`。
6. `row_not_locatable_ambiguous_rows`：SCOPED_ROW 因多個不同內容的 label 對應列而是 `UNKNOWN`。
7. `other_mechanism`：以上皆非；私有明細只記機械布尔欄與 outcome/reason，不寫值或名稱。

另在私有逐行明細記 orthogonal 機械欄：交付配對是否可解析、是否等於 label 對應列第三、四欄、答案配對是否出現在任一表格列第三、四欄、答案配對是否出現在 label 對應列第三、四欄、label 對應列數與 distinct 列文字數。這些欄位可重疊，不作主類別。

## 7. 上限估計（明確不是實測）

以下只是把已完成的 c0 行狀態、row-lock 保留未標行的結構性質、以及 M2 新旗標放入一個反事實帳；**不是重跑 L，也不是實測效果**。不允許寫成勝過／不如。

行數帳：

- `W_new`：M1 漏掉且 SCOPED_ROW 為 `FAIL` 的錯行數。
- `C_new_fp`：正確行中 M1 未標且 SCOPED_ROW 為 `FAIL` 的新增誤標數。
- 最好界：假設每個 `W_new` 都被修對、誤標沒有造成傷害，行層級最多多修 `W_new` 行。
- 最壞界：假設每個 `W_new` 都被修對，且每個 `C_new_fp` 都被改錯，正確行淨變化為 `W_new - C_new_fp`。

整份全對帳：

- baseline 使用交辦已核對的 L 整份全對數：正式批 119/156，複製批 125/160。本分析不重讀最終 L 報告。
- 最好上限：對每一份報告，若它有至少一行 M1 漏掉的錯行，且該報告所有 M1 漏掉的錯行都屬於 `W_new`，就把這份報告計為「可能被新增修復」；上界為 `min(總份數, baseline + 這種報告份數)`。這正是「整份裡剩下的錯行全部被 M2 新標出」的寬鬆最好情況。
- 最壞下降：先把含有至少一個 `C_new_fp` 的報告找出；再排除那些有任一 M1 未標非正確行（wrong／wrong_incomplete／parse_error／blank）的報告，因這些報告在 row-lock 保留未標行下不可能是 baseline 全對份。剩下份數與 baseline 取小，記為最大可能掉份數；最壞整份全對下界為 `baseline - 最大可能掉份數`。這是重疊最不利時的上限估計，不是實際掉份。

## 8. 凍結紀律

本檔與 `m2.py` 先提交，且該提交不含任何批次結果。看過結果後不得修改本檔規則或 `m2.py` 的判定、分類、合成或上限公式；若必須修改，另寫 v2，且 v1/v2 兩版結果都報。
