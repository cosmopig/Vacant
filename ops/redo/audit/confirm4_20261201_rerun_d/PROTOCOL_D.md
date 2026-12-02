# confirm4 抽樣重跑 d：預先定好的做法（2026-12-02 定稿，開跑前提交）

- 性質：描述性量測，不改 confirm4 的任何判定。
- 時程：在 confirm4 判定出來之前，不打開重跑結果與原結果的比對。
- 定案：交辦方 2026-12-02 核可。

## 目的

在 1004 完成 confirm4 一段時間後，同一台、同條件重跑一小部分格，看結果是否落在原本 5 個 rep 的範圍內。用來量測時間漂移與機器狀態的影響。

## 抽樣（已固定，選定時沒有看任何格的結果）

- 方法：對 1004 計畫 34 題 × 5 rep 的每個 (題, rep) 計算 `sha256("confirm4-c12b|<題>|r<rep>")`，由小到大取前 15 個題目不重複的 (題, rep)。每個都跑兩臂 A、P，共 30 格。

| # | 題 | 原 rep |
|---|---|---|
| 1 | pg_go_counting | r2 |
| 2 | pg_list_ops | r2 |
| 3 | pg_dot_dsl | r5 |
| 4 | pg_rest_api | r5 |
| 5 | pg_paasio | r2 |
| 6 | pg_proverb | r2 |
| 7 | pg_connect | r4 |
| 8 | pg_grep | r4 |
| 9 | pg_wordy | r3 |
| 10 | pg_dominoes | r2 |
| 11 | pg_bottle_song | r3 |
| 12 | pg_food_chain | r4 |
| 13 | pg_tree_building | r4 |
| 14 | pg_robot_name | r1 |
| 15 | pg_zipper | r1 |

- 延伸：若 30 格跑完、時間還夠，照同一個雜湊順序往下取 (題, rep)，可以和前面同題。下 10 個依序是：
  - pg_connect r5、pg_grep r3、pg_variable_length_quantity r1、pg_go_counting r4、pg_pig_latin r1、
  - pg_poker r3、pg_hangman r4、pg_scale_generator r4、pg_hangman r3、pg_two_bucket r5。
- 決定延伸前只看剩餘時間，不看結果。

## 執行

- 衍生計畫 `confirm4_rerun_d_1004`：
  - 由 `confirm4_vacantdo_pypi092_pi_gemma12b_1004.json` 複製而來。
  - 只改三個欄位：`id`、`tasks`（上表 15 題）、`reps`（1）。
  - 模型、provider、agent 指令、acceptance、grader、時限、seed、bank 全部相同。
  - 計畫檔開跑前提交，並記下 sha256。
- systemd 參數與 confirm4-1004 續跑後相同：`MemoryMax=3G`、`OOMPolicy=continue`、同一個 PyPI 0.9.2 venv 的 PATH 擋門。
- 新的 root `~/dev/ops/redo_runs/confirm4_rerun_d_1004`，不碰 confirm4 的 root。
- 開跑前重新讀回 1004 的模型、ctx、parallel、引擎，必須與 confirm4 凍結時相同。不同就不跑，回報交辦方。
- 已知差異（照實記錄，不另外處理）：
  - runner 用 `seed:題:rep` 決定一對兩臂的先後、用 `seed:rep` 決定題序。衍生計畫的 rep 一律是 1，所以兩臂先後與題序可能和原本那個 rep 不同。
  - 報告會逐格列出原本與重跑的臂序。
- 估計時間：30 格約 4.7 小時（1004 實測約 6.4 格／時）。

## 比較與報告（confirm4 判定出來之後才做）

1. 對照方式：每格重跑的 pass、accepted、attempts、wall，對照原本該 (題, 臂) 的 5 個 rep，不只對照被抽中的那個 rep。
2. 報告的比例，各附 Wilson 95% 區間：
   - 重跑通過與否和原 5 rep 的多數是否一致（3:2 以上算多數；5 rep 不會平手）；
   - 重跑落在原 5 rep 通過數的範圍內或範圍外（例如原本 0/5 而重跑通過，算範圍外）；
   - 重跑的 wall 落在原 5 rep 最小與最大值之間的比例；
   - 與被抽中那個 rep 的逐格一致率。
3. 重跑期間的 OOM kill：從 kernel log 機械取得並列出。
4. 不做假設檢定，不併入 confirm4，不改任何判定。
5. 結果寫成一份描述性筆記，放在 confirm4 的凍結後註記之後。

## 與 c-12B 的分工

c-12B 不新跑：confirm4 分析完後，直接從同台 5 個 rep 讀出「同條件下的重跑變異」，當描述性附錄。那份附錄會照實寫明：

- 各 rep 是否用同一提示；
- runner 與 agent 有沒有固定取樣種子。
