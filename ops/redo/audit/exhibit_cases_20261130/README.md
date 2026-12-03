# 展覽手機互動真實紀錄 JSON（E4B hardpy26）

這個目錄的 JSON 全部由 `build_cases.py` 從既有 run root 唯讀重建；不跑模型、不連網。輸出用 sorted keys、indent=1、UTF-8，並在結尾換行；相同輸入與相同本機 interpreter 下重跑應得到相同 bytes。

## ⚠ 先讀：哪個數字能對外說（決策方 2026-11-29 指示移到最前）

`ended=claimed_done` 用的「完成標記」是本目錄 `build_cases.py` **事後用 regex 掃最後回覆**得到的標籤，不是 pi／Vacant 的紀錄欄位；它比 `final_message_states_done`（只認肯定句宣告完成）**寬**。因此「它說做好了、其實沒過」對外只用 `states_done=true` 的數字（全批 A 臂失敗格 **29/69**），不用 claimed_done 的 46/69。

註：本節位置調整與 `clip_case_r5.json` 的 `final_message_states_done` 補值（見該檔 `corrections`）是 2026-11-29 依決策方指示的**手動編輯**；`build_cases.py` 重跑的輸出不含這兩處，其餘逐位元相同。

#### completion marker `task_is_complete` 的出處

`task_is_complete` **不是** pi 或 Vacant 寫進紀錄的欄位，也不是 redo／Vacant 要求 agent 說的固定通關語。它是本目錄 `build_cases.py` 的 `COMPLETION_PATTERNS` 裡第一個固定 regex 的名稱；`completion_marker()` 只在事後分析時比對最後回覆文字，命中才把這個名字寫進 `ended_basis`。

被比對的文字出自 pi JSON event stream：A 臂 `agent.log`、P 臂內層 `agent_stdout.log` 中 `type="message_end"` 且 `message.role="assistant"` 的最後一則事件；使用的欄位是 `message.stopReason`，以及 `message.content` 裡 `type="text"` 項目的 `text`。這些文字是 pi／模型寫的；redo／Vacant 把 pi 的 stdout 收進日誌，但不替 agent 產生這段回覆。

提示側也沒有要求完成宣告：`ops/redo/redo.py` 的 `DEFAULT_PROMPT` 只有 “Read goal.md and contract.md in this directory and do what they say. Use your tools to write the file.”；本批 P 臂是非 controller 的 restart mode，`vacant_network/adapters/restart.py` 每次內層嘗試用同一個 prompt，且檔案說明明寫這一層不讀 agent 說了什麼、只看驗收結果。因此 completion marker 是展覽重建資料時的事後分類規則，不是 pi 的完成事件、不是 Vacant 的裁決，也不能單獨證明工作真的完成。

同一個句子或分號子句裡，候選若出現在 `before …`、`to …`、`not/never/cannot …`、`if/whether/unless/until …`、`need/want/try/attempt/plan/intend to …` 這類前置語境，**不算**肯定句。完全判不到文字時是 `null`，不猜。

以下 6 個例子都取自本批紀錄原文，落盤前已過同一套遮蔽掃描；這裡只作規則示例，不表示該次驗收結果。

正例（判 `true`）：

1. “The task is complete.”
2. “The tests now pass successfully. I have implemented the requirements from `goal.md` and adhered to the structure in `contract.md`.”
3. “I consider the task complete.”

反例（判 `false`）：

1. “Now I should verify if the implementation meets all constraints before declaring the task complete.”
2. “Finally, I will execute the instructions detailed in both files using my available tools to complete the task and write the resulting file as requested.”
3. “The logic I wrote in the previous step is an initial, somewhat complex attempt to handle parsing, and it was not complete or robust, especially regarding the operator handling in the loop structure.”


## ended 判定依據（寫死規則）

使用的檔案與欄位：

1. A 臂：`cells/<task>/r<rep>/A/attempt_1/attempt.json` 的 `rc`、`timed_out`；pi event stream 在同格 `agent.log`。
2. P 臂內層：`cells/<task>/r<rep>/P/attempt_1/logs/vacant-work/restart-*/result.json` 的 `attempts[].rc`、`timed_out`；每次內層嘗試的 pi event stream 在 `attempt_<n>/logs/agent_stdout.log`。
3. pi event stream 的最後一則 assistant `message_end` 提供 `stopReason` 與最後回覆文字；模型呼叫數＝不重複的 assistant `message_end` 行數（沿用 `ops/redo/analysis/p_model_calls.py` 的定義）。

每一次嘗試都有 `ended_basis`：字串陣列，逐條列出判定用到的記錄檔、欄位值、event log 解析狀態、最後 `stopReason`、是否命中有肯定式完成標記，以及最後套用的規則。格式與 `clip_case.json` 的 `ended_basis` 相同，只是這裡把檔案與欄位寫完整。

判定順序：

- `timed_out=true` ⇒ `timeout`。
- `rc` 缺失、event log 缺失、有不可解析行、或沒有 assistant `message_end` ⇒ `unknown`（證據不足，不猜）。
- `rc != 0` ⇒ `error`。
- `rc == 0` 但最後 assistant `stopReason` 不是 `stop` ⇒ `error`。
- `rc == 0` 且 `stopReason='stop'`，**完整**最後回覆命中固定肯定式完成標記 ⇒ `claimed_done`。
- `rc == 0` 且 `stopReason='stop'` 但完整最後回覆沒有命中固定肯定式完成標記 ⇒ `error`。

`error_reason` 在非 error 時是 `null`；error 時是物件，`kind` 只有三種：

- `nonzero_rc`：行程回傳碼不是 0。即使最後 assistant `stopReason='stop'`、文字也肯定地說完成，仍依規則是 error。
- `stop_reason_not_stop`：`rc=0`，但最後 assistant `stopReason` 不是 `stop`。
- `normal_stop_no_completion_marker`：`rc=0` 且 `stopReason='stop'`，但完整最後回覆沒有肯定式完成／成功宣告。

「非 0 結束但模型正常停止並宣告完成」這類仍列 error；本批次數：三題 P 臂內層 0 次；四題 A 臂失敗格 0 次；全批 A 臂失敗格 0 次。

## 肯定式完成標記（固定規則）

`build_cases.py` 的 `COMPLETION_PATTERNS` 只承認肯定句，例如：`task/implementation/solution is complete`、`I consider the task complete`、`I have implemented/completed/fulfilled/finished`、`tests pass/passed`、`passed all tests`、requirements/instructions/specifications/constraints met/fulfilled/satisfied/implemented、meets/satisfies/fulfills/covers all requirements、`goal is achieved`、以及中文 `完成了／做完了／做好了／已完成`。

## `final_message_states_done` 的掃描範圍

`p_attempts_3tasks.json`、四題 JSON 的 A 臂 `baseline_runs`、以及 P 臂 `vacant_runs[].attempts` 的 `final_message_states_done`，掃描的都是同一份 JSON 公布的 `final_message_original`——也就是**已遮蔽、且截到 300 字**的文字。這麼做是為了讓讀者用公布檔就能複核此欄位；被截掉的後段不影響它。相反地，`ended` 是事件判定，掃描 pi event stream 裡的**完整**最後回覆。因此兩者可以不同：例如公布的 300 字前段只有 “before declaring the task complete” 時，`final_message_states_done=false`，但完整後段若另有肯定句，`ended` 仍可依完整紀錄是 `claimed_done`。event log 缺失／不可解析／沒有 assistant `message_end`／公布文字為空時，`final_message_states_done=null`。

## `delivered_attempt` 的出處與規則

`delivered_attempt` 只從 `vacant do` 自己的交付紀錄讀：`run/cells/<task>/r<rep>/P/attempt_1/logs/vacant-work/restart-*/result.json` 的 `delivered_attempt` 欄位。每筆 `delivered_basis` 都列出 `source_file`、`field`、`value`、讀取錯誤（無則 `null`）與選擇規則。讀不到、非正整數、或 0（沒有交付）都輸出 `delivered_attempt=null`。

選擇規則不是猜的：`vacant_network/adapters/restart.py` 的 `deliver_index` 選第一個 `accept=true`；如果全部沒過，選 `passed` 最多的一次，同分取最後一次。因此全部沒過時交付第 1 次或第 3 次都可能：前者代表第 1 次通過數較多，後者代表通過數同分而取最後一次。

## 彙總表

### 三題 P 臂內層嘗試（15 格、29 次內層嘗試）

| ended | 次數 |
|---|---:|
| claimed_done | 23 |
| timeout | 0 |
| error | 6 |
| unknown | 0 |

error 內部分類：{"normal_stop_no_completion_marker": 6}。

### 四題（bank_account、word_search、tournament、spiral_matrix）A 臂失敗格

| ended | 次數 |
|---|---:|
| claimed_done | 9 |
| timeout | 0 |
| error | 3 |
| unknown | 0 |

失敗格總數 12；claimed_done 佔失敗格比例 0.75；claimed_done 中 `final_message_states_done=true` 的次數 5。error 內部分類：{"normal_stop_no_completion_marker": 3}。

### 全批 26 題 × 5 的 A 臂

| ended（失敗格） | 次數 |
|---|---:|
| claimed_done | 46 |
| timeout | 0 |
| error | 23 |
| unknown | 0 |

A 臂總格數 130；通過 61；失敗 69；infra_void 0。claimed_done 佔失敗格比例 0.6666666666666666；claimed_done 中 `final_message_states_done=true` 的次數 29。error 內部分類：{"normal_stop_no_completion_marker": 23}。

這個比例要回答的問題：展覽要說「它說做好了、其實沒過」時，`claimed_done` 佔原生臂失敗格的比例決定能不能這樣說。這裡只給數字，不下結論。

## clip_case 與 r5 補充案例

`clip_case.json` 是原先由 reps 順序選到的 `ex_bank_account` r3；`clip_case_r5.json` 是交辦明確指定的 r5 補充案例。兩份 JSON 的 top-level、`failed_attempt`、`repair_attempt`、`sandbox_rerun` 欄位集合相同；r5 不改寫 r3 的檔案。

## 重現指令

在 repo 根目錄執行（只讀 run root 與題庫；會在沙箱中重跑 clip 案例留存的失敗版程式，不跑模型）：

```sh
python3 ops/redo/audit/exhibit_cases_20261130/build_cases.py \
  --run-root ~/dev/ops/redo_runs_colab/e4b_hardpy26_vacantdo_rc5_colab_20261122T081842Z/run \
  --bank-root ~/dev/ops/ref/bm_tasks/exercism_py_hard \
  --stage all
sha256sum ops/redo/audit/exhibit_cases_20261130/*.json
```

再執行一次同樣的 build 指令後重新 `sha256sum`；兩次同一批 JSON 的 sha256 應完全相同。輸出 deterministic 的前提是 run root、題庫、repo 內 `ops/redo/results/e4b_hardpy26_REPORT.json` 與計畫檔都不變，且本機 Python 版本不變（`python_version` 會進 clip  JSON）。

## 洩漏與隱私掃描

`final_message_original` 與測試輸出引文先整段掃 URL、email、IPv4、金鑰樣式、絕對 POSIX 路徑、localhost／internal-like hostname，命中換成 `[已遮蔽]`，再截到 300 字；因此欄名雖叫 original，公布的是「原文經固定遮蔽與截斷」。本批全部輸出遮蔽 5 次；依樣式：{"absolute_path": 5}。不列遮蔽原文。輸出落盤前對 JSON bytes 做 repo 級掃描（家目錄絕對路徑、IP、email、金鑰樣式）；命中會讓 build 失敗。

## 檔案

- `clip_case.json`、`CLIP_CASE_README.md`：15 秒短片單案（r3）。
- `clip_case_r5.json`、`CLIP_CASE_R5_README.md`：交辦指定的 r5 補充案例。
- `p_attempts_3tasks.json`：`ex_bank_account`、`ex_word_search`、`ex_tournament` P 臂 r1–r5 的逐次資料。
- `bank_account.json`、`word_search.json`、`tournament.json`、`spiral_matrix.json`：展覽四題。
- `summary.json`：ended 四分法彙總。
