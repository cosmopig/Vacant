# 凍結後說明 01：排除清單組成的「413」為筆誤（不改凍結文本）

- 對象：`decisions/prereg/PREREG_20261130_LOCAL_REPAIR_REPLICATION_DRAFT.md`（凍結提交 ead72aae2）第三節第 4 條與變更紀錄中的「原排除清單 413」。
- 事實：正式批的原排除清單（`excluded_titles.json`，正式批 `excluded_titles.summary.json` 記 `excluded_count` 411）是 **411** 個標題。「413」來自交辦方以 `grep -c .` 數該 JSON 檔的**行數**（含開頭 `[` 與結尾 `]` 兩行），誤當成標題數寫入交辦，再被寫進預註冊。
- 總數 651 不受影響：用抓取程式自己的 `load_exclusions` 對同一組輸入重算，聯集＝原清單 411 ＋ 正式批抓到的 80 組共 240 個標題（全部不在原清單內）＝ **651**；pilot2 football8（24 個標題）與 repairmat pilot（36 個標題）都已包含在原清單 411 內，不另增加。與抓取行程啟動時記錄的 `excluded=651`、凍結文本填入的標題 sha256 `b92f5eb1c3a437dc1e97f2f460e9af389fe914ef33f432197f5007aa7fe00251` 一致。
- 處置：凍結文本不改；本說明在任何正式格之前存檔（複製批尚未發射）。讀者應把「原排除清單 413」讀作「原排除清單 411（另 240 為正式批 80 組的標題）」。
- 決策方：vacant-hope（決策 session）2026-11-29 指示以此方式另存。
