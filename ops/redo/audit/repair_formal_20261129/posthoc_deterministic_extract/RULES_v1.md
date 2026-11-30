# 確定性程式直接擷取規則 v1（評分前凍結）

**這是事後描述性分析，不是預註冊比較；不做檢定。** 第一段只擷取與計數，不評分、不呼叫模型、不使用答案鍵，也不寫任何方法間優劣判定。

## 輸入邊界

- 只處理正式批八個 wave root 下每組 `r1`、`r2` 的 `c0`；總共 156 份初稿對應的必填行。
- 私有根目錄只從環境變數 `D2_PRIVATE` 取得；程式不寫死私有絕對路徑。
- 欄位規格只取 final materials manifest 每個 claim 的非答案欄位：`id`、`entity`、`label`、`template_line`、`source_pages`、`structure_type`。程式不讀取、不複製、不使用 `answer` 或 `truth` 欄位，也不 import 評分器。
- 內容只從該份 `c0/site_frozen/` 的凍結 HTML 讀取。不重跑任何格、不連網。

## 頁池判定

### 主定義 `fetched`：c0 實際抓取過的頁

1. 主來源是該 wave root 的 `access.jsonl`。
2. 只收同時符合下列條件的紀錄：`arm` 為 `c0`、`cycle` 為 0、HTTP status 為 200、host 等於該 `(set, rep)` 自己的來源主機。
3. 取出 URL path 的最終平面檔名，百分號解碼；只保留確實存在於該份 `c0/site_frozen/` 的 `.html` 檔。重複抓取去重。
4. 若 `access.jsonl` 不存在，才改用該 `c0/snapshot/vh/trace/projects/*/egress.jsonl` 中同樣限制（GET、200、自己的來源主機、frozen site 內平面檔）的紀錄。正式批檢查時 `access.jsonl` 皆存在；在此批上它與 egress 推出的頁集合一致。
5. `done.json` 的 URL 清單不作為主判定，因為它可包含 agent 嘗試過但未成功或不是 frozen site 內頁面的字串；`run/agent.log` 只作人工追查備援，不進入規則。

### 第二定義 `site_frozen`：整個凍結站

該份 `c0/site_frozen/` 底下所有平面 `.html` 檔都視為在頁池內，包括索引頁。兩種頁池定義分別擷取、分別計數。

## 實體到頁面

- 不做實體名模糊搜尋、不用模型推斷，也不從內文猜連結。
- 每一行的對應頁直接使用欄位規格中 pinned 的單一 `source_pages[0]`。若缺這個欄位或不是恰好一個頁，該行不可填，歸 `other/source_page_missing_from_claim_spec`。
- 因此「實體→頁」不是相似度匹配；`entity` 用於辨識必填行本身，頁面選擇完全由欄位規格的 pinned source page 決定。

## 表格、列、欄選擇

1. 用 stdlib `html.parser` 建簡易 DOM；忽略 script/style、隱藏節點、reference 類的上標與 increase/decrease 圖片。空白序列壓成單一空白。
2. 尋找第一個含有四欄標頭列的表格：第一欄正規化後為 `years`、第二欄含 `team`、第三欄含 `apps`。
3. 若表格有明確 career 段落標題，只取 `Senior career` 開始後的列，遇到下一個 career 段落即停止；若沒有明確段落，從上述 `years` 標頭之後開始取。
4. 資料列必須恰好四個直接 `th`/`td`  cell，依序解讀為 period、team、apps、goals。
5. team 正規化：去掉列首箭頭；若列首箭頭或結尾 `(loan)` 表示外借，統一成 `Team Name (loan)`。period 必須是四年份開頭，可帶一個結束年份或開放結尾；apps 必須是純十進位數字；goals 必須是括號包住純十進位數字。不符合的列不是有效 career row。
6. 目標列 label 由 `period + team + " apps (goals)"` 形成。欄位規格 label 若末端有空白加 `(n)` 且基底是完整 football label，`n` 視為同名列在頁面中的 1-based occurrence ordinal；否則不套用 ordinal。
7. 無 ordinal 時，恰好一個同名候選列才填；多個同名候選列一律不選，歸 `ambiguous_multi_row`。有 ordinal 時選第 n 個同名候選列；不存在或超出範圍歸 `other`。
8. 選中列後只取第三、四欄，輸出值正規化為 `apps (goals)`，例如整數文字轉成無前導零的十進位、中間恰一個空白。除此以外不做語義改寫、不跨列加總、不用其他表格或內文補值。

## 未填原因分類

- `page_not_in_pool`：pinned source page 不在當次頁池定義內。
- `table_parse_failed`：HTML 解析例外、找不到 career table 標頭、或 career table 無任何有效資料列。
- `ambiguous_multi_row`：無 ordinal 的 label 有多個同名候選列。
- `other`：不屬於以上三類；私有輸出在 `unfilled_detail` 寫明機制性細目，例如 `row_not_found`、`ordinal_out_of_range`、`unsupported_label_grammar`、frozen site 缺 pinned page。

## 輸出邊界

- 私有 JSONL 才有擷取值與逐行細目。
- repo 摘要只有聚合計數、原因分類計數、機制性 detail 計數與私有輸出 SHA-256；不含答案值、實體名、頁名、題目文字或私有路徑。
