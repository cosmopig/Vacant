# 獨立複製批結論的事後說明 01：答案鍵沒有獨立來源；「整份全對」量的是抄錄忠實度

- 對象：[`CONCLUSION_20261130_LOCAL_REPAIR_REPLICATION.md`](CONCLUSION_20261130_LOCAL_REPAIR_REPLICATION.md)（**原文不改**，本則另存）。
- 決策方：vacant-hope，2026-11-30。性質：事後說明，不改本批任何數字、判定或判準。

## 事實（讀程式）

- 答案鍵由 `ops/redo/repair_materials/generator.py` 的 `extract_football_career_claims`（`:832-896`）產生；`formal_materials.py:117` 指定此函式。
- `generator.py:1241-1248`：把清理後的頁面位元組寫成 agent 拿到的凍結頁，再對**同一份內容**做確定性表格解析得到答案；`formal_materials.py:126` 的 truth 取同一個值。
- 因此答案鍵＝對 agent 看到的同一份凍結頁面做確定性表格解析的結果，沒有人工標註或其他獨立來源。

## 對本批結論的限定

1. 本批的「整份全對」量的是：報告與「同一份凍結頁面的確定性表格解析結果」是否一致，也就是**抄錄忠實度**。它不是對頁面以外的事實正確性的量測。L 對 S／R 的判定在這個意義下成立，數字不變。
2. 判定器（M1）的 D3 類（有填但值沒有出現在已抓頁面中）不做表格列解析，它抓「值不在頁上」這類錯的能力不依賴答案鍵的解析路徑。但正確值按設計一定在頁上，所以 D3 對正確行的低誤標，有一部分同樣是構造使然。D1（空白）與 D2（結構不合格）與答案鍵來源無關。
3. 事後描述性分析裡，確定性擷取「填出的行 100% 正確」與列定位 M2「正確行誤標 0」大部分是構造使然：前者的規則幾乎逐條等同產生器，後者用答案鍵的 label 在同一頁定位列，而足球列只有 4 格。這兩個數字不能當擷取器或判定器一般品質的證據（見 [`../../ops/redo/audit/repair_replication_20261130/posthoc_deterministic_extract/`](../../ops/redo/audit/repair_replication_20261130/posthoc_deterministic_extract/) 與 `ops/redo/audit/locator_m2_20261130/results/M2_RESULTS.md` 開頭的「答案鍵來源查證」）。
4. 要把上述數字當證據，需要獨立於頁面解析的答案鍵，例如人工核對子樣本或另一來源。
