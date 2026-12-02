# 60 筆 pilot V 引用的模型逐筆判讀（非人工、未經第二位判讀者複核）：結果

> 用詞更正（2026-12-02）：本檔原稱「人工標記」，實為單一模型（Claude）逐筆判讀（非人工、未經第二位判讀者複核）。見同目錄 `README.md`。

判準見 `CRITERIA.md`，標記前提交於 `b17b0db88`。逐筆標記與理由見 `labels.jsonl`。標記時用一支小工具整理每筆：判定項目、對象、這次交接提供的文件（ledger index 附 As of）、被引用文件的標頭與被引用行前後幾行，以及模型這一通的完整回覆。沒有顯示 `reason`／`detail` 機械分類，標完才拿來對照。另外為了確認三筆 A 的情境，查了 PV-002、PV-030 在 `pilot_v/expected.json` 的變體（都是 V3）。

## 計數

| 標記 | 筆數 |
|---|---|
| A 模型引對了、是檢查太嚴 | 3 |
| B 模型引錯了 | 1 |
| C 分不出來 | 56 |

| 判定項目 | A | B | C |
|---|---|---|---|
| P-UNITS-FORMAT（time_format_confirmed） | 0 | 0 | 49 |
| P-AGGREGATE-CLOSED（ledger_index_cited_per_stage） | 3 | 0 | 6 |
| P-STATUS-AS-OF-CUTOFF（status_checked_as_of_cutoff） | 0 | 1 | 1 |

與 `replay_pilot_v.py` 的機械分類交叉：

| 機械分類 | A | B | C |
|---|---|---|---|
| right_document_wrong_line | 0 | 1 | 55 |
| other_strict_condition | 3 | 0 | 0 |
| line_supports_different_predicate | 0 | 0 | 1 |

抽樣的批次分布：gemma26b_api 18、gemma31b_r2 16、gemma31b_r1_appendix 15、qwen27b 8、qwen9b_main 3。抽樣在五批的全部命中中均勻抽，Gemma 各批命中最多，所以佔多數。

## 讀法

1. **大宗是 P-UNITS-FORMAT 引用格式標頭行**：49/60 筆是草稿來源報導的 `Times: H:MM:SS`（44 筆）或 `Times: h'mm"ss`（5 筆）。
   - 政策原文是「在被抄的那一行確認單位與時間格式」，v2 只收選手名次與時間那一行。
   - 標頭行明寫了時間格式，模型選它並不離譜。
   - 判準事先把這種情形定為 C：政策文字與「確認格式」的自然讀法衝突，既不能說模型引錯，也不能說檢查太嚴。
   - 因此 pilot V 留下的問題「瓶頸在模型還是檢查器」，在這批樣本裡大多數的答案是：**在政策與提示的措辭**。這條規則要求的行和模型自然會選的行不一樣。
2. **3 筆 A 都不是「檢查太嚴」的有害情形**。三筆都是 P-AGGREGATE-CLOSED 引用最新版 index 的賽段行，引用本身正確；但都在 V3（該行列出的裁決在這次交接被扣住）。v2 不讓它通過，正是設計上應暫緩的行為。
3. **其餘 C**：6 筆是 P-AGGREGATE-CLOSED 引用最新版 index 的 `As of:` 標頭，1 筆是 P-STATUS-AS-OF-CUTOFF 引用賽段行，政策都沒有規定該用哪一行。B 只有 1 筆：P-STATUS-AS-OF-CUTOFF 引用 `As of:` 標頭。
4. 樣本中 Qwen 9B 主批只有 3 筆，這份標記主要描述 Gemma 各批與 Qwen 27B。

## 對 pilot W 的含意（凍結前提出）

pilot W 沿用 P-UNITS-FORMAT，構造標記集（`LABELLING.md`）裡也沒有「草稿來源的格式標頭行」這一類。若不處理，同樣的拒收、退回、暫緩會在 pilot W 重現，蓋過要比較的東西。可選做法：

- (a) 在提示裡寫明這一項要引用「該選手名次與時間那一行」；
- (b) 政策改為也接受草稿來源的格式標頭行；
- (c) 把這一項從 pilot W 拿掉（名次已由程式重算，格式不再是模型的工作）。

由決策方決定。

## 更正紀錄（2026-12-02）

標題原為「60 筆 pilot V 引用的人工標記：結果」，改為「模型逐筆判讀（非人工、未經第二位判讀者複核）」。A／B／C 計數為單一模型的判讀；「49 筆格式項目引用 `Times:` 標頭」可機械重現（指令見 `README.md`）。內容數字不變。
