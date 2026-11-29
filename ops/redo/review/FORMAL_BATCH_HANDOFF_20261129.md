# 正式批無人值守執行與接手指令（2026-11-29）

正式批（預註冊 `decisions/prereg/PREREG_20261129_LOCAL_REPAIR_FORMAL_DRAFT.md`，凍結 a2d4fa5d9，凍結後更正 3d1ecb09c）由本機驅動腳本無人值守執行：`~/dev/ops/ctl/repairformal_driver.sh`（私有、不進 git），以 systemd user unit `repairformal-driver` 執行。

## 驅動做什麼（依序）
1. 等第 1 批（14:04:21Z 手動發射，計畫 1fd4fc430）完成；某台不乾淨就同 root 同計畫續跑一次，再不乾淨就停。
2. 每批之前：檢查兩台 LM Studio 都載著 `qwen/qwen3.5-9b`、`loaded_context_length=262144`；在沒有 runner 執行時處理新抓到的教材（`formal_materials.py --all`）並 finalize（`--finalize --cutoff 2026-11-29T18:00:00Z`）。
3. N：已通過組數達 80 → N=80；到 18:00:00Z 仍 <80 → N＝通過組數（<60 就停、不判讀）。
4. 用凍結的 `make_wave_plans.py` 產生第 k 批（抓取完成序號 10(k−1)+1..10k；奇→1003、偶→1004），只把私有絕對路徑換成 `${D2_PRIVATE}`，記 `ops/redo/audit/repair_formal_20261129/waveKK_launch.json`，提交推上（推送前若需合併遠端，會先核凍結檔 sha 未變），再發射 `repairformal-wKK-<host>`（MemoryMax 4G）。
5. 全部批完成後才執行：洩漏檢查 v2 → **凍結分析程式** `ops/redo/analysis/formal_analysis.py`（sha a50aedce…）→ 結果 `ops/redo/audit/repair_formal_20261129/results/` 提交推上。
6. 任何一步失敗：寫 `~/dev/ops/ctl/repairformal_driver.NOTICE` 並以非 0 結束。狀態在 `~/dev/ops/ctl/repairformal_driver.state`，日誌 `~/dev/ops/ctl/repairformal_driver.log`，各批 runner 日誌 `~/dev/ops/ctl/repairformal_wKK_<host>.log`。

## 接手指令
- 看狀態：`systemctl --user is-active repairformal-driver; tail -n 20 ~/dev/ops/ctl/repairformal_driver.log; cat ~/dev/ops/ctl/repairformal_driver.state; cat ~/dev/ops/ctl/repairformal_driver.NOTICE`
- 驅動中斷後續作（會從 state 的 `last_wave` 與 `N` 接著做）：
  `systemd-run --user --unit=repairformal-driver2 --collect -q -p MemoryMax=1G /bin/bash ~/dev/ops/ctl/repairformal_driver.sh`
- 只剩分析沒做時（全部批已完成）：
  `cd ~/dev/wt/e1prime && . ~/dev/ops/d2_private.env && PYTHONPATH=. python3 ops/redo/analysis/formal_analysis.py --roots $(ls -d $D2_PRIVATE/repairformal_w*_q9_* | tr '\n' ' ') --manifest $D2_PRIVATE/realrev_formal_20261129/materials_formal_v2/final/manifest.json --out-dir ops/redo/audit/repair_formal_20261129/results`
  然後 `git add ops/redo/audit/repair_formal_20261129/results && git commit && git push origin agy/e1prime:auto/redo`（pre-commit leakcheck 會跑）。
- **盲性**：全部批完成前不得執行 `formal_analysis.py` 或任何評分器；runner 日誌裡的 flagged 計數不得彙整回報。
- 失敗處理依預註冊：runner 失敗續跑一次（infra）；兩台模型被卸載或 ctx 改變 → 停、回決策方（不要自行重載）；凍結檔 sha 變了 → 停。
