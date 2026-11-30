# 人工檢查量訊號 v1（評分前凍結）

**這是事後描述性分析，不做檢定，也不下「可取代人工」的結論。** 本段只抽「不看隱藏答案或隱藏評分就已經存在」的紀錄訊號，估計若人只看被規則標出的交付需要看多少份。`signals.py` 與本檔不讀 `cell.json`；`attempt.json` 的 `grade`／`grade_pass`／grader 欄位、題目內容、程式碼、答案與隱藏評分都不是輸入。

## 分析單位與批次邊界

- 分析單位：非作廢批次內 `cells/<task>/<rep>/P/`（colab 批次為 `run/cells/<task>/<rep>/P/`）底下一個**終態、非 infra-void** 的 P 臂交付。
- 終態外層嘗試取 `attempt_<N>` 中 N 最大者；`void_*_attempt_*` 是重試旁支，不是交付。沒有 `attempt.json`、讀不出 `attempt.json`、或終態 `void` 欄位非空的 P 目錄不進交付分母，只在批次摘要列 `excluded_p_dirs` 計數。
- `redone` 的「重開」指 `vacant do` 內部 restart 次數（`result.json` 的 `attempts` 長度），不是外層 harness 的 `attempt_1` 編號。
- 批次名含 `smoke`、`void` 或 `WITHDRAWN` 不收。批次內 `REPORT.json` 的撤回／作廢狀態、`BATCH_DONE.json` 的撤回／作廢標記、或批次旁 `.WITHDRAWN*` 標記會排除；這些標記只用來判定是否作廢，不把其中的效果狀態或聚合计數抄進輸出。沒有解開的 `cells/`／`run/cells/` 者列為 `no_extracted_cells`。

## 欄位白名單

程式先把 JSON 複製成只含下列欄位的分析表示，之後才計算訊號。白名單外欄位不可用；尤其 `grade`、`grade_pass`、grader detail、`first_problem`、stderr tail、工作區內容、答案與題目文字都不在內。

### `attempt_*/logs/vacant-work/*/result.json`

- 頂層：`accepted`、`delivered_attempt`、`max_attempts`、`mode`、`acceptance_integrity`、`acceptance_integrity_reasons`、`outside_changes`、`protected_outside_changes`、`acceptance_dependencies_changed`、`not_delivered`、`conflicts`、`write_back_conflicts`、`post_missing`、`trace_post_missing`、`coverage`、`trace_coverage`、`non_utf8_paths`
- `acceptance`：`kind`、`integrity`、`integrity_reasons`
- `attempts[]`：`attempt`、`accept`、`passed`、`run`、`status`、`acceptance_kind`、`tests_tampered`、`config_ignored`、`rc`、`timed_out`、`time_limit_s`、`wall_s`、`spawn_error`
- `receipt`：`recorded`、`schema`、`seq`
- `changed`：`conflict`
- `coverage`／`trace_coverage`：`steps`、`gaps`、`post_missing`、`scan_disabled`

### `attempt.json`

- 頂層：`started`、`argv0`、`provider`、`timeout_s`、`workspace_changed`、`void`、`rc`、`timed_out`、`wall_s`
- `acc`：`accept`、`kind`、`passed`、`run`、`status`、`tests`、`tests_tampered`

`acc` 只是工作區驗收結果，不是隱藏評分；`grade` 與所有 grader 欄位明確排除。

## assistant 最後訊息來源

1. pi：外層 `attempt_*/logs/sessions/*.jsonl`。每個內部 restart 嘗試通常有一個 session；先用 session 標頭 `cwd` 對到 `delivered_attempt`，對不到才按檔名時間順序取第 `delivered_attempt` 個，最後 fallback 最新一個。取該 session 中最後一則 `role=assistant` 訊息的文字部分。
2. OpenCode：此歸檔格式沒有上述 session 檔；fallback 到最終交付內部嘗試的 `logs/vacant-work/<restart>/attempt_<N>/logs/agent_stdout.log`，取 JSONL 最後一個 `type=text`／`part.type=text` 事件的文字。這是 agent 的輸出紀錄，不是外層 harness 自己的狀態列。
3. 外層 `attempt_*/agent.log` 是 `vacant do`／harness 的狀態紀錄，**不**當成 assistant 宣告；只用它掃固定缺口字串（例如 `inputs not fully traced`、`post_missing`）作為舊版 `result.json` 缺欄位時的補充。

最後訊息原文不寫入任何輸出。`claims_done` 只存布林值；私有逐筆檔最多存來源種類與來源檔 sha256。

## `claims_done` 寫死關鍵字規則

正規化前原文直接匹配；任一正向 pattern 命中且前面 48 字元內沒有緊鄰否定詞就算宣告完成。否定詞：`not`、`never`、`cannot`、`can't`、`couldn't`、`could not`、`unable`、`failed`、`incomplete`、`without`、`未`、`無法`、`无法`、`沒有`、`没有`、`不能`。

正向 pattern：

- `explicit_done`：`done`、`completed`、`complete`、`finished`
- `successfully_completed`：`successfully implemented/completed/fixed/finished`
- `tests_pass`：`tests/checks pass/passed/passing`，可有 `all`／`all of the`／`are`／`now`
- `ready`：`ready/complete for/to delivery/review/use`
- `zh_completion`：`已完成`、`完成了`、`做完`、`搞定`、`全部/所有測試(都)通過`、`全部/所有测试(都)通过`
- `ja_completion`：`完了しました`、`全てのテスト(が)通過`、`すべてのテスト(が)通過`

這是關鍵字規則，不是語義判定；漏判與誤判都留給第二段描述，不在本段調整。

## 訊號定義

| 訊號 | 定義 |
|---|---|
| `accept_failed` | 最後交付的驗收不是 `True`。優先取 `result.json` 中 `attempts[ delivered_attempt ].accept`；缺該項取頂層 `accepted`；再缺才取 `attempt.json` 的 `acc.accept`。`False` 與 `null`/不可判定都算沒過；完全沒有驗收證據時本訊號為 false，另以 `acceptance_evidence_missing` 標出。 |
| `redone` | `result.json` 的 `attempts` 長度大於 1。 |
| `all_attempts_failed` | `attempts` 非空，且每一次 `accept` 都不是 `True`。 |
| `gap_inputs_not_traced` | `acceptance_integrity` 或 `acceptance.integrity` 為 `untraced`／`unverified`／`inputs_not_fully_traced`；或任一 `acceptance_integrity_reasons`／`acceptance.integrity_reasons` 非空；或外層 `agent.log` 含固定字串 `inputs not fully traced`。 |
| `gap_post_missing` | `post_missing`／`trace_post_missing`／`coverage.post_missing`／`trace_coverage.post_missing` 為 true、正數或非空字串；或 integrity 理由含 `post_missing`；或外層 `agent.log` 含固定字串 `post_missing`。 |
| `claims_done` | 最後 assistant 訊息被上述寫死關鍵字規則判定為宣告完成。沒有訊號來源或沒有 assistant 訊息時為 false。 |
| `result_missing` | 沒有可解析的 `result.json`。 |
| `acceptance_evidence_missing` | 三個驗收來源（delivered attempt、頂層 `accepted`、`attempt.json acc.accept`）都沒有可用欄位。 |
| `assistant_message_missing` | 找不到 session／agent stdout 中的 assistant 訊息。 |
| `tests_tampered_any` | 任一內部嘗試 `tests_tampered` 非空，或終態 `attempt.json` 的 `acc.tests_tampered` 非空。 |
| `delivered_attempt_timed_out` | 最後交付內部嘗試的 agent 行程 `timed_out` 為 true；`result.json` 缺失時用終態 `attempt.json` 的 `timed_out`。這是 agent 行程逾時，不是驗收行程逾時。 |
| `any_attempt_timed_out` | 任一內部嘗試的 agent 行程 `timed_out` 為 true；`result.json` 缺失時用終態 `attempt.json` 的 `timed_out`。 |
| `acceptance_dependencies_changed` | `acceptance_dependencies_changed` 非空。 |
| `outside_changes_any` | `outside_changes` 或 `protected_outside_changes` 非空。 |
| `write_back_conflicts_any` | `write_back_conflicts`、`conflicts` 或 `changed.conflict` 非空。 |
| `not_delivered_any` | `not_delivered` 非空（含被跳過目錄下的檔案；這是紀錄缺口訊號，不單獨表示交付錯）。 |
| `receipt_not_recorded` | `receipt` 存在且 `recorded` 明確為 false；缺 `receipt` 不當 true。 |

## 輸出邊界

- repo 摘要 `signals_v1_summary.json` 只含批次名、交付數、訊號計數、規則「需要看」計數／比例、批次排除計數、白名單與私有逐筆檔 sha256。不含題目逐筆內容、答案、程式碼、隱藏評分或私有絕對路徑。
- 私有逐筆 `signals_v1.jsonl` 可有題目代號與 rep，供第二段 join；不含最後訊息原文、驗收失敗文字、程式碼、答案或隱藏評分。
- 本段不讀 `cell.json`。第二段若要 join 隱藏評分，必須另派並以本檔與 `RULES_v1.md` 為凍結前提。
