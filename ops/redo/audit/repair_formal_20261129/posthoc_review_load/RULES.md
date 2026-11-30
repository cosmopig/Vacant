# 事後描述性分析規則 v1：正式批上「人只需要看哪些」

**這是事後描述性分析；只涵蓋單一任務族（正式批的網頁表格修復）；不做檢定，也不下「可取代人工」的結論。**

本檔在查看任何本分析的計算結果前寫死。若之後要改規則，必須另標 v2；v1、v2 兩版都要報，不得覆寫 v1。

## 0. 輸入邊界與禁止事項

- 只讀正式批已有的凍結輸出、`c0/report.md`、`c0/flags.json`、`L/cell.json`、L 最終 `report.md`、final materials manifest，以及必要的 L 輪次 metadata。
- 解析與評分直接重用凍結的 `ops/redo/analysis/formal_analysis.py` 及其既有函式：`load_manifest`、cell 讀取、`score_cells`、`score_report_text`、`detector_rows`、`detector_aggregate`。不另寫報告行解析器或答案評分器。
- 評分器固定為正式批主評分器 `v2.1`。
- frozen 程式雜湊必須為：  
  `formal_analysis.py` = `a50aedce4d700cdf62e0ca8f943137affd1897240fb0a075cae35ef67f1c4dd3`；  
  `scorer_v2.py` = `3b796b3a0515833d275406752355b4e71d5cf59b634f9102c61392fdf46712ce`；  
  `expT_feedback.py` = `8cec6ac8f6cdae2ea8ec94daf38eae2a53096f51b0b85cada6c7799c4bc1d3d4`。  
  任一不符即 fail-closed。
- 不重跑任何格、不呼叫模型、不連網。
- 不讀取、不複製、不輸出答案值、實體名、頁名、題目文字或私有絕對路徑。repo 輸出只可有計數、比例、欄位名、檔名與 SHA-256。
- 逐行／逐份明細只放私有輸出目錄；明細也只含 `(set, rep, claim_id)`、填寫狀態、verdict、旗標狀態與整份狀態，不含答案值或題材內容。
- 若 cell  artifacts 缺損、malformed、重複、缺少指定 cell、runner log 有未捕捉 ERROR、偵測表 integrity mismatch，或旗標含 manifest 未知 claim id，即 fail-closed。
- `--frozen-analysis` 指向同批凍結 `formal_analysis.json` 時，重算的 c0 偵測表核心計數（rows_total、filled_rows、blank_rows_excluded、parse_error_rows_excluded、correct_rows、wrong_rows、correct/wrong rows flagged 的分子分母）必須與凍結輸出相同；任一不同即 fail-closed。這是輸入一致性檢查，不用來挑選或修正結果。

## 1. 共同列層定義

以下完全沿用 `formal_analysis.py` 的偵測表分母：

-一行「有填」：該行經凍結 parser 得到非空值；空白、缺失、`____`、明示 unknown/not-found 都視為未填。
- 一行「已填可判」：有填，且 `v2.1` verdict 是 `correct`、`wrong` 或 `wrong_incomplete`。
- `parse_error` 有填但不進入已填可判分母；空白／缺失也不進入。
- 一行「錯行」只限已填可判行中 verdict 為 `wrong` 或 `wrong_incomplete` 者；`correct` 為對行。
- join key 固定為 `(set, rep, claim_id)`。

## 2. c0 初稿：行層級訊號

訊號固定為 `L/cell.json:c0_flagged_ids` 的 claim id membership。這與凍結偵測表相同。

在全部 c0 初稿行上報：

1. **要看的比例**＝被標的已填可判行 ÷ 全部已填可判行。
2. **涵蓋的錯行比例**＝被標且錯的已填可判行 ÷ 全部錯行。
3. **沒被標、直接收下的行裡錯的比例**＝沒被標且錯的已填可判行 ÷ 沒被標的已填可判行。

交辦方預期值為：

- 要看的比例 `480/2462`；
- 涵蓋的錯行比例 `460/480`；
- 沒被標、直接收下的行裡錯的比例 `20/1982`。

必須由資料重算並逐項比對。任一項分子或分母不同，照實報實算值、預期值與數值差，不得為了吻合而改規則。

## 3. c0 初稿：整份層級訊號

以每份 c0 初稿 `(set, rep)` 為單位；正式批應為 156 份。「整份全對」完全沿用 `formal_analysis.py:score_report_text` 的 `full_correct`：該份所有必填行的 verdict 都是 `correct`，有一行空白、缺失、parse error、wrong 或 wrong_incomplete 即不是整份全對。

報四格：

| c0 是否有任何行被標 | 整份全對份數 | 有錯（非整份全對）份數 | 合計 |
|---|---:|---:|---:|
| 沒有 | A | B | A+B |
| 有 | C | D | C+D |

另報：

- 人若只打開有被標的報告，要看的份數比例＝`C+D` ÷ 全部 c0 份數。
- 會放過的其實有錯份數＝`B`。
- 放過份數占全部有錯份數比例＝`B` ÷ `B+D`；若 `B+D=0` 則 rate 為 null。

## 4. L 臂修完之後

訊號是「L 最後一輪結束時仍被標的行」。先在凍結輸出、`L/cell.json` 與 L 輪次 metadata 中尋找這個欄位；本版只接受欄位 `L/cell.json:final_flagged_ids`，並在有輪次 metadata 時另報它是否與最後一輪 `post_flagged_ids` 的集合一致。此一致性交查只報告，不用來改寫訊號。

- 若任何格都找不到該欄位，L 部分只寫「無此欄位，無法計算」。
- 若只有部分格有該欄位，只對有有效欄位的格計算，並照實報覆蓋份數；不得自行推估缺欄位的格。
- 欄位必須是 list；list 內 id 轉成字串後使用。非 list 視為缺欄位。c0 或 L 為 infra-void 的格不進入 L 修完後表，並另報排除份數。

以 `final_flagged_ids` 為訊號、以同一格 L 最終 `report.md` 的凍結 parser＋`v2.1` verdict 為結果，重算第 2 點的行層級三個比例與第 3 點的整份層級四格、看件比例、放過有錯份數與占比。此處不交辦方預期值比對。

## 5. 空白行拆分

空白／缺失行在凍結偵測規則下一定會被標。第 2 點與第 4 點的行層級表都要把被標行拆成兩個互斥類：

- **空白造成**：在被評分的那份報告中未填的被標行。
- **有填但可疑造成**：在被評分的那份報告中有填的被標行；這類可再記 correct、wrong/wrong_incomplete、parse_error 的計數，但 parse error 仍不進已填可判分母。

各自報：

- 要看數（該類被標行數）；
- 涵蓋錯行數（該類中被標且符合第 1 節錯行定義的行數；空白類依定義不會涵蓋已填可判錯行）。

另報：空白行總數、被標空白行數、未被標空白行數。若出現未被標空白行，照實報，不把它改寫成被標。

整份層級（c0 與 L 修完後都算）另報有被標份數的三個互斥類：

- `blank_only`：有行被標，且所有被標行都是空白造成；
- `filled_suspicious_only`：有行被標，且所有被標行都是有填但可疑造成；
- `both`：同一份同時有兩類被標行。

另報 `any_filled_suspicious = filled_suspicious_only + both`。

## 6. 輸出與複製批套用方式

- repo 輸出：`review_load_formal.json` 與 `REVIEW_LOAD_FORMAL.md`。開頭都必須有本檔第一句的三點範圍聲明；只含計數、比例、欄位名、輸入雜湊與私有明細 SHA-256。
- 私有輸出：逐行與逐份 JSONL 明細，repo JSON 只記各檔案 basename 與 SHA-256。
- 腳本以 `--roots`、`--manifest`、`--frozen-analysis`、`--out-dir`、`--private-out-dir` 參數化。套用到獨立複製批時，只更換這些參數所指位置，並把輸出檔名改成該批名稱；不得改本 v1 規則。**現階段不准對複製批執行。**
- 若 root basename 不是正式批 frozen shape，cell 目錄結構、rep key、重複／缺漏／runner ERROR 的 fail-closed 規則仍照 `formal_analysis.py`；host 只從 basename 末端 `_1003` 或 `_1004` 識別，host 不進入本分析的任何比例。
