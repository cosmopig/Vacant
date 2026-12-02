# confirm4 凍結後註記 01：1004 runner 中斷與續跑（2026-12-02）

本註記只記錄執行事件，不含任何結果判讀；寫作時沒有計分、沒有讀任何格的評分內容。凍結的計畫、題目、時限、模型與 `freeze.json` 都沒有改。

## 事件

- 2026-12-02T02:25:55Z：1004 最後一格完成（`pg_variable_length_quantity/r3/A`）。
- 2026-12-02T02:29:13Z：kernel 的 memory cgroup OOM killer 結束了 1004 那個 systemd unit 裡的一個 `python3` 子行程（anon-rss 約 3.0 GiB）。
  - 這個 unit 的記憶體上限是 `MemoryMax=3G`，與 1003 相同，是發射時就設定的。
  - 被結束的行程不是 runner 本身。它屬於正在跑的格：行程樹是 runner → `vacant` → `pi` → `python3`，也就是受測 agent 在格內執行的 Python。
- systemd 的 transient unit 預設 `OOMPolicy=stop`：unit 內有行程被 OOM 結束後，整個 unit 會被停掉。
  - runner 收到停止訊號後寫下「收到中斷：正在跑的那一格會被丟掉（下次續跑重做），已完成的格保留」，結束碼 130。
  - journal 原文：`confirm4-1004.service: A process of this unit has been killed by the OOM killer.`，接著 `Failed with result 'oom-kill'`。
- 原因：受測 agent 在格內執行的程式碼超過 unit 記憶體上限。外部沒有送中斷，也不是 1004 連線或 LM Studio 的問題。
- 1003 的 unit 不受影響，持續在跑。
- 停機時段：約 02:29Z 到 03:30Z，約 1 小時。

## 受影響的格

- 被丟掉的格：`pg_variable_length_quantity/r3/P`（只有未完成的 `attempt_1`，沒有 `cell.json`）。
- runner 續跑時會整格刪掉重做（`redo.py` `run_cell`：「上一次被中斷的半成品：整格重來」）。續跑前，這個半成品目錄已原樣複製到本機的 confirm4 紀錄目錄 `interrupt_1004_20261202T022913Z/`，附 SHA256SUMS。該目錄在 repo 外，裡面也有續跑前的 run log 與 runner.log。我沒有看它的內容。
- 已完成的 157 格保留不動。

## 續跑前檢查（2026-12-02 約 03:29Z 讀回 1004）

| 項目 | 凍結時 | 讀回 |
|---|---|---|
| model | gemma-4-12b-it-qat | gemma-4-12b-it-qat（已載入，idle） |
| ctx | 262144 | 262144 |
| parallel | 4 | 4 |
| engine | cuda12-avx2@2.73.0 | llama.cpp-win-x86_64-nvidia-cuda12-avx2@2.73.0（selected） |

四項都與凍結時相同。1004 另裝有 2.83.0 引擎，但沒有被選用。

## 續跑

- 時間：2026-12-02T03:30:51Z。
- 完成格數：續跑前 157/340。
- 指令：與原本發射相同的計畫與 root，systemd 參數也相同（`MemoryMax=3G`、同 PATH 與工作目錄、同 PATH 擋門）。

```
systemd-run --user --unit=confirm4-1004 --collect -q -p MemoryMax=3G \
  --working-directory=~/dev/wt/devin-m2 --setenv=HOME=~ --setenv=PATH="<pypi_0.9.2_venv>/bin:$PATH" \
  /bin/bash -c 'test "$(command -v vacant)" = "<pypi_0.9.2_venv>/bin/vacant" || exit 9;
    exec python3 ops/redo/redo.py run --plan ops/redo/plans/confirm4_vacantdo_pypi092_pi_gemma12b_1004.json \
      --root ~/dev/ops/redo_runs/confirm4_1004 >> ~/dev/ops/redo_runs/confirm4_meta/run_1004.log 2>&1'
```

- 與原指令唯一的差別：log 改成附加（`>>`），原本是覆寫（`>`）。目的是保留中斷前的紀錄，不影響執行。
- 續跑開始時，runner 會把已完成格重印到 run log，這是 runner 的正常行為。

## 已知風險（不改條件）

- 重做的格可能再次超過記憶體上限，使 unit 再停一次。若發生，照同樣程序再記一筆註記、再續跑。
- 不改 `OOMPolicy`，也不改記憶體上限。改了等於讓兩台的執行條件不同。
- 1003 的設定相同，也有同樣的可能。
