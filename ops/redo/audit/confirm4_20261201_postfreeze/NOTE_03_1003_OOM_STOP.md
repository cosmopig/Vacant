# confirm4 凍結後註記 03：1003 撞到記憶體上限、unit 停止；照註記 02 加 OOMPolicy=continue 續跑

- 性質：凍結後的執行紀錄，不改計畫、題目、判準或分析。寫這份註記時沒有看任何結果：沒有讀 runner.log（只原樣複製保存），進度只看 cell.json 數量與 unit 狀態。

## 發生了什麼

- 2026-12-02T16:23:54Z，1003 的 kernel log 記到一次 memcg OOM kill：記憶體群組是 `confirm4-1003.service`，被殺的是格內一支 python3（anon-rss 3,084,544 kB，上限 `MemoryMax=3G`）。
- 1003 仍是發射時的設定 `OOMPolicy=stop`（註記 02 只改了 1004），所以整個 unit 被停，runner 收到 SIGTERM 以 130 結束。
- 當時完成 317/340。正在跑的兩格（jobs 2）沒有寫出 cell.json：`pg_affine_cipher/r5/P`、`pg_sgf_parsing/r5/A`。尚未開始的 21 格都在 r5。
- 證據（本機，不進 git）：`~/dev/ops/redo_runs/confirm4_meta/interrupt_1003_20261202T162354Z/`，內含兩格半成品、當時的 runner.log 與 run_1003.log 原樣副本、`kernel_oom.txt`、`unit_journal.txt`、SHA256SUMS。這次 OOM 也在持續記錄的 `oom_kernel_live.txt` 裡。

## 處理

- 照註記 02「1003 若撞到上限，同樣加 `OOMPolicy=continue` 續跑，並補註記」：續跑的 `systemd-run` 加 `-p OOMPolicy=continue`，其餘與 1004 續跑完全相同（`MemoryMax=3G`、PATH 擋門、工作目錄、計畫、root、`redo.py`）。
- 續跑前核對：
  - 計畫內容與 root 的 RUN.json 記載逐欄相同；
  - 1003 的 LM Studio 載入 `gemma-4-12b-it-qat`，ctx 262144、parallel 4，狀態 IDLE；
  - OOM 記錄 unit `confirm4-oomlog` 仍在跑。
- 續跑：2026-12-02T16:27:56Z，續跑前 317/340。runner 會把沒有 cell.json 的兩格整格重做；兩格半成品已先保存，依註記 02 不進任何分析。

## 對分析的影響

- 照註記 02 預先定下的規則：OOM 格由 kernel log 機械對應（OOM 時間落在哪一格的執行區間），主分析保留、敏感度分析排除該題兩臂、該 rep。
- 這次 OOM 發生時正在跑的兩格，都是之後被丟棄重做的半成品；重做後的格照常判定。若重做時又撞到上限，同樣由 `oom_kernel_live.txt` 機械對應。
- 兩台差異更新：1004 自 2026-12-02T03:38:21Z 起、1003 自 2026-12-02T16:27:56Z 起都是 `OOMPolicy=continue`。在那之前，撞到上限會停掉整個 unit（1004 兩次、1003 一次，都已保存並重做）。
