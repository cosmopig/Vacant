# 確認批次 vs pilot／冒煙：空白初稿差異調查（2026-11-29）

唯讀比對確認批次足球組、第一批 pilot 與 run2 冒煙。頁面 byte 數、抓取次數、token 與指令形態都是聚合統計；不含答案值、條目名、主機位址或私有路徑。

## 結論

**差異不是由單一教材屬性或設定造成：頁面大小、HTML 原始度、索引／外層 wrapper、任務提示、pi 版本與 models.json 的取樣欄位都不能解釋空白率差異；確認批次 1004 的 agent-facing contextWindow 反而比 pilot／冒煙小。最接近直接原因的差異是 agent 實際走法：確認批次 1004 的足球組多數在整頁或索引初探後改用窄 grep／分段補抓，逐步把模板填完（50 份只有 1 份全空白、0 份 context exhaustion）；pilot／冒煙的空白份則常在少數整頁 curl 或寬 grep 後停止在寫入前，或在大段原始 HTML、重抓與 context-edit／壓縮之後丟失已讀內容，最後以 context exhaustion 收場。頁面大小是放大器而非充分條件——pilot A 類中位頁面比確認批次足球小仍大量空白；smoke2 A 類 6/6 頁超過 50 KiB 且 B 類有約 1 MiB 離群頁，會提高整頁注入與重抓的成本。**

## (a) 頁面大小分布

只計內容頁，不計 `index.html`。

| 教材／子集 | 頁數 | 中位 bytes | 最大 bytes | >50 KiB |
|---|---:|---:|---:|---:|
| 確認批次足球，全部 | 60 | 65,349.5 | 392,852 | 45/60 (75.0%) |
| pilot，全部 A/B/C | 36 | 131,691 | 575,165 | 27/36 (75.0%) |
| pilot，A 類 | 12 | 47,183 | 205,136 | 5/12 (41.7%) |
| pilot，B 類 | 12 | 109,634.5 | 278,363 | 10/12 (83.3%) |
| pilot，C 類 | 12 | 334,417 | 575,165 | 12/12 (100.0%) |
| smoke2，全部 A/B | 12 | 97,266 | 1,011,485 | 11/12 (91.7%) |
| smoke2，A 類 | 6 | 119,945 | 158,410 | 6/6 (100.0%) |
| smoke2，B 類 | 6 | 66,800 | 1,011,485 | 5/6 (83.3%) |

解讀：確認批次足球也有 75% 頁面超過 50 KiB；pilot A 類中位頁面反而較小。因此「頁面比較大」不能單獨解釋 pilot／冒煙空白。smoke2 的大頁比例與約 1 MiB 離群頁仍是重要風險放大器。

## (b) 頁面提供方式與 HTML 形式

| 項目 | 確認批次足球 | pilot / smoke2 |
|---|---|---|
| 凍結站產生 | realrev Wikipedia 凍結教材；每組取 cycle 0 供 c0 使用 | repair-materials 產生器；同樣把 cycle 0 複製成該格來源站 |
| 外層 HTML | 簡單 doctype/html/body 包裝 | 同樣是簡單 doctype/html/body 包裝 |
| 索引頁 | 簡單連結清單 | 簡單連結清單 |
| HTML 清理 | 去 script/style、改寫同組內部連結；其餘接近原始 Wikipedia infobox/table HTML | 去 script/style，另外去 hidden/display-none、reference sup、age-only span、裝飾箭頭等 |
| 共同模板指令 | 「Fill each blank with the exact current value as shown on the site.」 | 同一句 |

解讀：兩邊都不是把原始網站包進複雜 wrapper，也不是一邊有索引一邊沒有。repair 教材的 sanitizer 理論上更積極、更乾淨；HTML 是否「同樣原始」也不是空白差異的充分解釋。

## (c) 任務提示與模板行數

| 項目 | 確認批次足球 | pilot | smoke2 |
|---|---:|---:|---:|
| 模板數 | 20 | 12 | 4 |
| 模板行數 | 19–24（中位 21.5） | 19 | 19 |
| 每份模板空白行 | 15–20 | 15 | 15 |
| 模板字元數，中位 | 1,347 | 733.5 | 866 |
| c0 user prompt 字元數 | 276（100/100） | 277（24/24） | 277（2/2） |

解讀：c0 的實際 user prompt 幾乎相同；模板也不是 repair 教材比較長。確認批次反而常有 16–20 個空白行，高於 repair 教材固定 15 行。提示長度與行數不能解釋差異。

## (d) pi 與 models.json

| 項目 | 確認批次 | pilot run1 | smoke2/run2 131k |
|---|---|---|---|
| pi 套件版本 | 0.87.1 | 0.87.1 | 0.87.1 |
| 模型 id | qwen/qwen3.5-9b | qwen/qwen3.5-9b | qwen/qwen3.5-9b |
| API / compat | openai-completions；developer role false；reasoning effort false | 同左 | 同左 |
| maxTokens | 8,192 | 8,192 | 8,192 |
| samplingParams | reasoning_effort none | reasoning_effort none | reasoning_effort none |
| agent-facing contextWindow | 1003：32,768；1004：65,536 | 兩台 65,536 | 兩台 131,072 |
| 自動壓縮／context edit | pi 預設機制啟用；session 可見 `context_edit` 事件 | 同左 | 同左 |

解讀：除 contextWindow 外，模型設定關鍵欄位一致；pilot run1 兩台都是 65,536，不小於確認批次 1004 的 65,536，smoke2 更是 131,072。因此空白不是因為 pilot／冒煙的 agent-facing 設定視窗比確認批次小，也不是 maxTokens、compat 或 sampling 差異。

## (e) 實際讀頁指令、重抓與終止形態

「full／grep／segment」是對含來源站 curl 的 bash 指令分類：full＝未接 grep 或 head/tail/sed/awk/cut；grep＝接 grep；segment＝接分段／截頭尾工具。同一份可以同時使用多類。

| 組別 | 初稿 | 全空白 | context-exhausted | 中位 curl 指令 | 用過 full | 用過 grep | 用過 segment | 中位最大 input tokens | 中位累計 input tokens |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 確認足球 1004，全部 | 50 | 1 | 0 | 11.5 | 49/50 | 39/50 | 37/50 | 49,003.5 | 509,139 |
| 確認足球 1004，非空白 | 49 | 0 | 0 | 11 | 48/49 | 38/49 | 36/49 | 48,973 | 500,742 |
| pilot 1004，全部 | 12 | 9 | 9 | 5 | 12/12 | 8/12 | 7/12 | 21,099.5 | 71,645 |
| pilot 1004，空白 | 9 | 9 | 9 | 5 | 9/9 | 6/9 | 4/9 | 20,946 | 70,243 |
| pilot 1004，非空白 | 3 | 0 | 0 | 5 | 3/3 | 2/3 | 3/3 | 42,403 | 102,232 |
| smoke2 1003 | 2 | 2 | 2 | 9.5 | 2/2 | 2/2 | 1/2 | 59,674 | 334,776 |

access log 的互補統計：確認足球每份內容頁抓取中位 7 次、85/100 份至少抓到 3 個內容頁；pilot 中位 4.5 次、17/24 份至少抓到 3 個內容頁；smoke2 中位 8.5 次、2/2 份至少抓到 3 個內容頁。pilot 空白份只有 7/14 抓到 3 個內容頁，非空白份 10/10 抓到 3 個內容頁；但 smoke2 兩份都抓到 3 頁仍空白，所以「沒抓到頁」本身也不是充分條件。

典型差異：確認 1004 成功份會對每一行或每一年區間做窄 grep，把輸出維持在小片段後持續填表；pilot 空白份常在少數整頁 curl 後終止，smoke2 則即使改用 grep，也因寬 regex／上下文行把大段表格或 HTML 放進 context，接著重抓與 `context_edit`，最後沒有走到寫入。既有 `smoke_token_asymmetry` 個案也指向同一路徑：截尾丟掉頁首資訊、grep 失敗、壓縮後反覆重讀與重抓。

## 限制

- 這是事後唯讀調查，不是隨機介入；行為差異可能部分來自模型 sampling 的隨機走法。
- input token 是 session 記錄的每次請求 input 欄位聚合，不等於 LM Studio 伺服器內部同時平行請求的精確 KV 配置。
- 確認批次 1003 的 32,768 contextWindow 本來就有大量空白，不適合當「沒有空白問題」的主對照；本表以 1004 足球組為主對照。
