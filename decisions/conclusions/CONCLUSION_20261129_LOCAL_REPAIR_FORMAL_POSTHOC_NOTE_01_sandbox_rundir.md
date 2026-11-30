# 正式批結論的事後說明 01：擋門 (b)／(c) 沒有驗到 run 目錄的實際組態；回溯查核沙箱可見範圍

- 對象：`decisions/conclusions/CONCLUSION_20261129_LOCAL_REPAIR_FORMAL.md`（**原文不改**，本則另存）。
- 決策方：vacant-hope，2026-11-30（複製批凍結後說明 03 的同一裁決第 3 點）。
- 性質：事後說明，不改正式批的任何數字、判定或判準。

## 事實

1. 正式批的 16 份 wave 計畫（`ops/d2/plans/formal/repairformal_w0*_q9_*.json`）都設 `agent_sandbox: bwrap_netns`、`private_live: ~/dev/ops/d2_private_live`。runner 以 `--root ${D2_PRIVATE}/repairformal_w*_q9_*` 執行。
2. 沙箱由 `ops/d2/bwrap_expT_agent.sh` 建立：live 目錄與該輪輸出目錄（pi `--session-dir`）以 `--bind X X` **原路徑**掛載。輸出目錄在 `--root` 底下，也就是**私有區底下**；live 目錄在私有區外。
3. 正式批的冒煙擋門 (b)（沙箱負對照）當時以私有區外的連結目錄當 live／runroot 執行，**沒有驗到 run 目錄在私有區底下的實際組態**。在實際組態下，負對照的 `N6a_ls_d2_private`（沙箱內列私有區必須失敗）與 `N7_mounts_match_allowlist` 照字面不會過。複製批 2026-11-30 第一次擋門失敗看到的就是這個現象，見 `ops/redo/audit/repair_replication_20261130/POST_FREEZE_NOTE_03_gate_bc_runtime_config.md`。

## 回溯查核（可重現，已重現）

- 程式版本：`bwrap_expT_agent.sh` 最後修改是 `495012a51`（2026-11-28T02:17Z），`run_expT.py` 最後修改是 `b2f94a1ea`（2026-11-29T09:49Z），兩者都早於正式批開跑（2026-11-29T14:05Z）。因此現行程式就是正式批當時的掛載組態。
- 方法：兩台各一次，照正式批形狀重建：root 直接放在私有區下、run 目錄在 `cells/<set>/<rep>/<arm>/round_1/run`、live root 在 `~/dev/ops/d2_private_live`，`bwrap_netns`。用與 runner 相同的呼叫方式進沙箱，從沙箱內走遍整個私有區樹。機械判定：看得到的目錄只能是通往自己 run 目錄的上層或自己 run 目錄內，看得到的檔案只能在自己 run 目錄內。只記計數。檢查腳本（私有）sha256 `d3aa82ff887be7b17423322524575f7362ea206dc4cc4d32d2e2e1e1b5a48c1e`。

| 主機 | 私有區可列出 | 看到的目錄數 | 通往 run 目錄的層數 | 看到的檔案數 | 鏈外目錄 | 自己格以外的檔案 |
|---|---|---:|---:|---:|---:|---:|
| 1003 | 是 | 8 | 7 | 1（自己格的標記檔） | 0 | 0 |
| 1004 | 是 | 8 | 7 | 1（自己格的標記檔） | 0 | 0 |

- 結論（機械）：正式批的沙箱內，只看得到私有區根目錄、通往自己 run 目錄的那一串目錄名，以及自己這格的內容。看不到其他批次、教材、答案鍵或其他檔案。這是依現行（與當時相同的）程式與掛載參數重建的結果，不是當時那些格的原始沙箱的直接紀錄。

## 對結論的影響

沒有。可見範圍只有目錄名與自己格的內容，和正式批的越界判讀不衝突。正式批結論的數字與判定都不變。複製批照同一組態執行（決策方裁決 (c)），兩批的實際執行組態相同。

## 給下一份預註冊

擋門 (b) 改寫成「以正式格實際組態執行」（run 目錄、live root、netns socket 路徑都與 runner 實際掛載相同）。
