# 列定位判定器 M2 事後描述性分析結果（2026-11-30）

**事後描述性分析；只涵蓋單一任務族；不做檢定；不寫勝過／不如；上限估計不是實測。**

本檔只含計數與比例；不含答案值、實體名、頁名、題目文字或私有路徑。兩批分開報告，不合併。
SCOPED_ROW 本體逐位元凍結；M2 只是 `M1 OR SCOPED_ROW_FAIL` 的機械合成，`not_locatable` 不加旗。

## formal

### 1. M2 新增旗標與 not_locatable

| 項 | 數 | 比例 |
|---|---:|---:|
| 錯行總數（wrong＋wrong_incomplete） | 480 | — |
| M1 漏掉的錯行 | 20 | 0.041667 |
| M2 新標出的 M1 漏錯行 | 18 | 0.9 |
| M2 新增旗標落在正確行（誤標） | 0 | 0.0 |
| correct／wrong 行中 not_locatable | 12 | 0.004874 |

not_locatable 原因（total／correct／wrong；wrong 欄含 wrong_incomplete）：

| 原因 | total | correct | wrong |
|---|---:|---:|---:|
| `ambiguous_label_rows` | 12 | 10 | 2 |

### 2. M2 仍未標出的錯行形狀

| 類別 | 行數 |
|---|---:|
| `format_equivalent_scorer_rejected` | 0 |
| `answer_key_page_version_mismatch` | 0 |
| `correct_value_not_in_fetched_pages` | 0 |
| `same_row_other_column` | 0 |
| `row_not_locatable_no_label_row` | 0 |
| `row_not_locatable_ambiguous_rows` | 2 |
| `other_mechanism` | 0 |

`other_mechanism` 的機械分解（不是新主類別）：wrong_incomplete 0、交付配對可解析 0、SCOPED_ROW pass 0、not_locatable 0。若 wrong_incomplete 佔多數，其機制是列定位器只做列內包含性查核，不做成分完整性查核。

### 3. 判斷用數字表（上限估計，不是實測）

| 項 | 數 |
|---|---:|
| 行層級最好界：最多多修行 | 18 |
| 行層級最壞界：正確行淨變化 | 18 |
| baseline 整份全對 | 119／156 |
| 整份全對最好上限 | 128／156 |
| 可能新增修復的報告份數（寬鬆上界） | 9 |
| 含新增正確行誤標的報告份數 | 0 |
| 最壞情況最大可能掉份數 | 0 |
| 整份全對最壞下界 | 119／156 |

## replication

### 1. M2 新增旗標與 not_locatable

| 項 | 數 | 比例 |
|---|---:|---:|
| 錯行總數（wrong＋wrong_incomplete） | 733 | — |
| M1 漏掉的錯行 | 19 | 0.025921 |
| M2 新標出的 M1 漏錯行 | 19 | 1.0 |
| M2 新增旗標落在正確行（誤標） | 0 | 0.0 |
| correct／wrong 行中 not_locatable | 12 | 0.004478 |

not_locatable 原因（total／correct／wrong；wrong 欄含 wrong_incomplete）：

| 原因 | total | correct | wrong |
|---|---:|---:|---:|
| `ambiguous_label_rows` | 12 | 10 | 2 |

### 2. M2 仍未標出的錯行形狀

| 類別 | 行數 |
|---|---:|
| `format_equivalent_scorer_rejected` | 0 |
| `answer_key_page_version_mismatch` | 0 |
| `correct_value_not_in_fetched_pages` | 0 |
| `same_row_other_column` | 0 |
| `row_not_locatable_no_label_row` | 0 |
| `row_not_locatable_ambiguous_rows` | 0 |
| `other_mechanism` | 0 |

`other_mechanism` 的機械分解（不是新主類別）：wrong_incomplete 0、交付配對可解析 0、SCOPED_ROW pass 0、not_locatable 0。若 wrong_incomplete 佔多數，其機制是列定位器只做列內包含性查核，不做成分完整性查核。

### 3. 判斷用數字表（上限估計，不是實測）

| 項 | 數 |
|---|---:|
| 行層級最好界：最多多修行 | 19 |
| 行層級最壞界：正確行淨變化 | 19 |
| baseline 整份全對 | 125／160 |
| 整份全對最好上限 | 135／160 |
| 可能新增修復的報告份數（寬鬆上界） | 10 |
| 含新增正確行誤標的報告份數 | 0 |
| 最壞情況最大可能掉份數 | 0 |
| 整份全對最壞下界 | 125／160 |

## 私有逐行明細存證

| 批 | rows | bytes | sha256 |
|---|---:|---:|---|
| formal | 2818 | 1399379 | `69ce3db611d6f2b8e8899556e9a7597b670cd1b7c72881b94288988a282c8985` |
| replication | 2864 | 1434893 | `cbbc9409eeae379aaa94936b9a4664184b1e0eaa8161e0eb1a0f158d39aae196` |
