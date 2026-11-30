# Runbook：方向 C Colab 基線批操作補充（2026-11-30）

- 對應預註冊：`decisions/prereg/PREREG_20261129_C_CODE_BASELINE_COLAB.md`。
- 本文件只記固定操作流程；不改任何凍結值、計畫或設定。

## 停止一個批次（不停 VM）

固定順序：

1. **先**在本地該批次 `state.json` 寫 `stopped_utc` 與 `stop_note`（原檔另存），並在批次目錄寫 `VOID_NOTICE.txt` 或 `SUPERSEDED_NOTICE.txt`；
2. **再**停掉本地對應的 keepalive／launch 單元；
3. **最後**才殺 VM 上的批次行程（用 `/srv/redo/batch.pid` 的行程群組，不准 `pkill -f`），並在 VM 的 `bootstrap.log` 追加停止原因；
4. 重用同一 session 時 `launch_batch.sh --reuse-session` 會自動保存舊 venv。

理由：本地 state 沒標停止時，預算看門會把它當成在跑的批次，可能停掉共用的 session（2026-11-30 事故）。
