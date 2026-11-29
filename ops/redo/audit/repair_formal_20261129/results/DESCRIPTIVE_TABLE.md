# 本地修復正式批描述表（凍結分析輸出重排）

- 來源：`formal_analysis.json`（generated_utc `2026-11-29T18:13:40Z`；analysis program sha256 `a50aedce4d700cdf62e0ca8f943137affd1897240fb0a075cae35ef67f1c4dd3`）。
- 製表規則：只重排已輸出的欄位；整份全對數與 token 均值／比值**由 formal_analysis.json 的 cell_scoring_summary 逐格加總**。不做新檢定、不插補、不重新評分。
- 主評分版本：v2.1；v2 只並列。S 的實作目錄名是 TB。

## 1. 五臂整份全對數／156

| 臂 | v2.1 整份全對 | v2 整份全對（並列） |
|---|---:|---:|
| A | 87/156 | 86/156 |
| S | 91/156 | 90/156 |
| L | 119/156 | 118/156 |
| R | 102/156 | 101/156 |
| F | 145/156 | 145/156 |

## 2. 按主機分層的組差（只描述，不檢定）

### L−S

| 主機 | 組數 | 點估計（每組整份全對數差） | 組差計數 |
|---|---:|---:|---|
| 1003 | 39 | +0.3077 | 0:28、+1:10、+2:1 |
| 1004 | 39 | +0.4103 | 0:25、+1:12、+2:2 |

### L−R

| 主機 | 組數 | 點估計（每組整份全對數差） | 組差計數 |
|---|---:|---:|---|
| 1003 | 39 | +0.2308 | -1:1、0:29、+1:8、+2:1 |
| 1004 | 39 | +0.2051 | -1:1、0:29、+1:9 |

v2 與 v2.1 的此分層表相同。

## 3. token 均值比（used_tokens_total）

分母格數：兩個比值都是 L=156、對照臂=156；`used_tokens_total` 缺失 0 格、infra-void 0 格，因此沒有作廢格需要剔除。非基礎設施缺失／部分報告依凍結分母規則仍保留。

| 比值 | mean_tokens(L) | 對照臂 mean_tokens | 比值 |
|---|---:|---:|---:|
| L/S | 907969.15 | 990954.67 | 0.916257 |
| L/R | 907969.15 | 908533.75 | 0.999379 |

## 4. 修復行數：改對錯值 vs 格式補齊（v2.1 transitions）

`transition_counts` 的廣義 W 已把有填非 correct 合在一起（`wrong`、`wrong_incomplete`、`parse_error`），所以廣義 W→C 只有行數；可拆粒度照 formal_analysis 已有的 `strict_wrong_to_correct` 與 `format_completion_to_correct` 列出，不重算。

| 臂 | 廣義 W→C 行數（合併） | 改對錯值：strict wrong→correct | 格式補齊：wrong_incomplete＋parse_error→correct |
|---|---:|---:|---:|
| L | 367 | 187/239（0.782427） | 180/394（0.456853） |
| R | 267 | 105/239（0.439331） | 162/394（0.411168） |

## 5. E5 成本腿

- 可配對 cells：156；成本可算 cells：152；成本缺失 cells：4；用於組均值比值的組數：74。
- 比值點估計：formal_analysis.json 未輸出；本表不重算。
- 95% bootstrap 區間（照抄）：[0.6517453220676482, 0.7295420505960921]。
- 條文判定：**不可評估**（`evaluable=false`、`upper_at_most_1=null`）。原因：4 格缺少 `c0_fetch_tokens`（原因欄位均為 `no_source_host_fetch_tool_call`）；凍結條文規定成本資料不完整時該腿報「不可評」，不得插補。
- 準確腿照抄：F 整份全對 145、L 整份全對 119、`holds=true`；兩腿同時成立：`false`。

## 6. 4 格無抓頁工具呼叫的 c0 形狀

人工閱讀這 4 份 c0 的 agent 事件流與 report.md；以下只寫形狀與行數，不寫候選值、答案、實體名、頁名或路徑。行數中的「列出行」指 `- ` 開頭的行；「空白占位」指該行仍含 `____`。

| 格 | report.md 形狀 | 頁面取得形狀 |
|---|---|---|
| set_08 r2 | 總行數 21；列出行 17；空白占位 17；有填值 0。未成功寫入；report.md 保持模板形狀，17 個列出行全是空白占位。 | 未取頁：只有一次 edit 嘗試且失敗；沒有 read/bash/curl/wget，也沒有讀本地 index 或頁面 HTML。 |
| set_41 r2 | 總行數 24；列出行 20；空白占位 20；有填值 0。未寫入；report.md 保持模板形狀，20 個列出行全是空白占位。 | 未取頁：讀過 report.md；嘗試讀本地 index 失敗（ENOENT）；之後只有 ls/find 類巡檢，未成功讀取 index 或頁面 HTML；無 curl/wget。 |
| set_61 r1 | 總行數 19；列出行 15；空白占位 15；有填值 0。未寫入；report.md 保持模板形狀，15 個列出行全是空白占位。 | 未取頁：讀過 report.md；以 ls/find 巡檢，並用 cat 讀了數個非頁面 JSON 狀態／設定檔；未讀本地 index 或頁面 HTML；無 curl/wget。 |
| set_63 r2 | 總行數 0；列出行 0；空白占位 0；有填值 0。report.md 是零位元組空檔，沒有任何列出行。 | 未取頁：只有一次 write（內容長度 0）成功；沒有 read/bash/curl/wget，也沒有讀本地 index 或頁面 HTML。 |

## 7. 本表不做的事

- 不重新評分、不重跑 formal_analysis、不補算 formal_analysis.json 沒有輸出的估計量。
- 不把描述性分層、token 比或 E5 成本腿解讀成額外檢定。
