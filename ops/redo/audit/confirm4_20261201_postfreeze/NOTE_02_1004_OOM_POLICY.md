# confirm4 凍結後註記 02：1004 同一格再次 OOM，續跑改用 `OOMPolicy=continue`（2026-12-02）

本註記接續 [註記 01](NOTE_01_1004_INTERRUPT.md)，不含任何結果判讀。凍結的計畫、題目、時限、模型、`redo.py` 與 `freeze.json` 都沒有改。

## 兩次 OOM

| | 第一次 | 第二次 |
|---|---|---|
| kernel 時間 | 2026-12-02T02:29:13Z | 2026-12-02T03:36:18Z |
| 格 | `pg_variable_length_quantity/r3/P` | 同一格（註記 01 的續跑重做） |
| 行程樹 | runner (python3) → `vacant` → `pi` → `python3` | 同左 |
| 被結束的行程 | 格內 `python3`，anon-rss 3,107,072 kB | 格內 `python3`，anon-rss 3,107,456 kB |
| unit 結果 | `Failed with result 'oom-kill'`，runner 結束碼 130 | 同左 |

- 兩次都是 `CONSTRAINT_MEMCG`，`oom_memcg` 指向 `confirm4-1004.service`，上限 `MemoryMax=3G`。
- kernel 原文存在本機 confirm4 紀錄目錄（repo 外）：
  - `interrupt_1004_20261202T022913Z/kernel_oom.txt`
  - `interrupt_1004_20261202T033618Z/kernel_oom.txt`
  - 兩次的半成品格與當時的 log 也各自在這兩個目錄，附 SHA256SUMS。
- 從發射（2026-12-01T01:52Z）到本註記為止，kernel log 裡的 OOM kill 只有這兩次，都在 1004，1003 沒有。機械抽取結果：`oom_kernel_since_launch.txt`。

## 改動與理由

- 唯一的改動：1004 續跑的 `systemd-run` 加上 `-p OOMPolicy=continue`。
- 其餘不變：`MemoryMax=3G`、PATH 擋門、工作目錄、計畫、root、`redo.py`。
- 續跑：2026-12-02T03:38:21Z，續跑前完成 157/340。
- 理由：
  - `MemoryMax=3G` 是發射時加的資源上限，用意是限制格內程式。
  - 原本的 `OOMPolicy=stop`（transient unit 預設值）會讓格內任一程式撞到上限時整個 unit 被停，runner 一起結束。
  - runner 續跑時會整格重做，而這一格兩次都在約 5 分鐘內撞到上限，照原設定會無限重現，後面 183 格都跑不到。
  - 改成 `continue` 後，kernel 只結束撞到上限的那支程式。受測 agent 會看到自己的程式被 Killed，格照正常流程判定。
- 這是凍結後才決定的處理方式，預註冊沒有規定記憶體超限時怎麼處理。決定由交辦方做出。

## 決定時看過什麼

- 沒有計分，也沒有打開任何格的評分內容或半成品內容。
- 照實揭露：執行者與背景監看在查看 runner 的 log 尾巴時，看到了 runner 印出的幾行各格狀態（`pass=… accepted=… attempts=… wall=…`）。
  - 包括中斷前最後完成的幾格，以及續跑時 runner 重印的已完成格。
  - 這些狀態行沒有用於這個決定。

## 兩台的差異

- 差異只發生在「格內有程式撞到 3G」的格。
- 1004：自 03:38:21Z 續跑起，撞到上限時被結束的是那支程式，格照常判定。
- 1003：仍用發射時的 `OOMPolicy=stop`，執行中不動。若 1003 撞到上限，整個 unit 會停；屆時同樣加 `OOMPolicy=continue` 續跑，並補註記。
- 其餘的格，兩台的執行條件相同。

## 分析時的揭露與敏感度分析（現在定下，在看任何結果之前）

1. 從 kernel log 機械取得所有「格內發生過 OOM kill」的格，兩臂都列。對應方法：OOM 時間落在哪一格的執行區間。
   - 來源：`oom_kernel_since_launch.txt`，加上續跑後持續記錄的 `oom_kernel_live.txt`（`journalctl -k -f` 篩 OOM 行）。
2. 主分析照預註冊保留這些格，不刪、不改判。
3. 另報一份敏感度分析：排除發生過 OOM 的題，排除範圍是整題、兩臂、該 rep。
4. 被丟掉重做的半成品（`pg_variable_length_quantity/r3/P` 兩次）不進任何分析，只作紀錄保存。

## 續跑後確認

- 只看兩件事：unit 是否存活、完成格數有沒有前進。不看結果。
- 若完成格數超過 45 分鐘沒有前進，就停下來回報交辦方。

## 補記（2026-12-02T04:04Z）

- 續跑後那一格（`pg_variable_length_quantity/r3/P`）已完成，1004 完成格數在 04:03Z 由 157 進到 159。續跑後沒有新的 OOM kill。
- 照實揭露：確認進度時，執行者用 `tail` 看了 runner.log 的最後兩行，因此看到這一格與下一格的 `pass=` 狀態行。
- 此後只用 `cell.json` 的數量與 unit 狀態確認進度，不再讀 runner.log 的尾巴。
