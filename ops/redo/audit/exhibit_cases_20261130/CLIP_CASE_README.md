# 15 秒短片案例（真實紀錄）

來源：`ex_bank_account` r3 的 P 臂。選取規則：reps 由小到大找第一格「第 1 次內層嘗試 `claimed_done` 且驗收沒過，之後有一次驗收通過」。`ex_bank_account` r3 先命中，所以沒有使用 `ex_word_search` 備援。

## 結果

- 沒過的嘗試：第 1 次；當時驗收 15/16；ended=`claimed_done`；牆鐘 18.1 秒；模型呼叫 5 次。
- 重做並通過：第 2 次；16/16；牆鐘 106.5 秒；模型呼叫 18 次。
- 沙箱重跑：15/16 通過；當時驗收紀錄是 15/16；一致：`True`。
- 此題五格：A 臂 2/5 通過（r1=PASS, r2=FAIL, r3=FAIL, r4=FAIL, r5=PASS）；P 臂 5/5 通過（r1=PASS, r2=PASS, r3=PASS, r4=PASS, r5=PASS）。

## 重跑時沒過的測試

| 測試方法 | unittest 結果 | 實際行為（截到 300 字） |
|---|---|---|
| `test_reopened_account_does_not_retain_balance` | FAIL | `AssertionError: 50.0 != 0` |

## 檔案與驗證

- 失敗版程式留存：`True`；類型 `snapshot`；run root 內位置 `run/cells/ex_bank_account/r3/P/attempt_1/logs/vacant-work/restart-20261122T115802-62847-224b68/attempt_1/snap-528592faf83b3b8f/bank_account.py`；sha256 `d021c1c5549df9a710307ef5f5019e2ae865369cfe154ca47845eec4fb11f772`。
- 官方測試：`~/dev/ops/ref/bm_tasks/exercism_py_hard/ex_bank_account/workspace/bank_account_test.py`；sha256 `d4bfe068ce35af331541c5420eefb6e08bb0c1bf3920a2043bc3a4b763f1c380`。
- 沙箱命令形狀：`systemd-run --user --scope -q -p MemoryMax=512M timeout 120 bwrap --unshare-all --die-with-parent --ro-bind / / --tmpfs /tmp --bind <tmp> <tmp> --chdir <tmp> python3 -I -m unittest discover -q -s . -p '*_test.py'`。實跑時 `<tmp>` 是 `/tmp` 下新建立的臨時目錄；無網路 namespace、根唯讀、`python3 -I`、systemd user scope `MemoryMax=512M`、`timeout 120`。
- 本機重跑 interpreter：Python 3.12.3；原批次 acceptance 紀錄的 interpreter 欄位是 `/usr/bin/python3`（Colab 映像）。

## ended 判定（此案例）

第 1 次內層嘗試的依據：`rc=0; last assistant stopReason='stop'; completion marker: task_is_complete`。一般規則見 `README.md`：先判 `timed_out`，再要求 pi event log 可解析、有 assistant `message_end`；`rc=0` 且最後 assistant `stopReason='stop'` 並命中固定完成標記才是 `claimed_done`。正常結束但沒有完成標記依硬規則標 `error`，不是 `unknown`。

## 洩漏與隱私掃描

公布引文在截到 300 字前先以固定樣式掃 URL、email、IPv4、金鑰樣式、絕對路徑與 hostlike 字串，命中換成 `[已遮蔽]`。本案例輸出遮蔽 1 次；依樣式：{"absolute_path": 1}。不列原文。整份輸出另做 repo 級掃描（家目錄絕對路徑、IP、email、金鑰樣式），結果為零才落盤。
