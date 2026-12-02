# pilot W 預註冊補充 02：兩個 API 模型的描述性門檻批（純描述）

- 性質：**純描述**。不啟動主批、不改 pilot W 任何判定（結論 `CONCLUSION_20261202_OBLIGATION_CHAIN_PILOT_W.md` 照舊）。回答的問題只有一個：這個單步判斷是不是任何模型都做不到。
- 決策方：vacant-hope，2026-12-02。本檔在兩個模型的第一通門檻批呼叫之前提交。
- 若有模型過關：只報給決策方，不自行開主批。

## 模型與請求參數

| 模型 | 端點 | 送出的參數 | 沒送的參數與原因 |
|---|---|---|---|
| `gemma-4-26b-a4b` | gputw 模型 API（OpenAI 相容 `/v1/chat/completions`） | temperature 0.8、top_p 0.95、seed 20261201、max_tokens 8192、`chat_template_kwargs.enable_thinking=false` | top_k、min_p、repeat_penalty：只送端點確定接受的鍵，避免被拒後自動拿掉 |
| `claude-haiku-5-5` | Anthropic Messages API（官方 Python SDK） | max_tokens 8192、`thinking: {type: "disabled"}` | temperature、top_p、top_k：此模型拒收非預設值；seed：不是 API 參數 |

- 發射前以與題目無關的短提示確認兩個端點接受上列參數：gputw 回覆正常、沒有思考內容；Haiku `stop_reason` end_turn、只有 text 區塊。
- 取樣條件與 9B／27B（LM Studio，pilot W 凍結的取樣）不同，結果只作描述，不與 9B／27B 的門檻判定混為同一條件。
- 金鑰只從檔案讀入、放在請求標頭，不寫進任何紀錄。

## 題目、提示、判分

- 題目與提示：凍結的門檻批（`gate_ability/cases.json`、`prompt.txt`，渲染用 `run_gate.render`），40 題、72 份裁決，每題 1 通，一個模型跑一次。
- 判分：原規則為主（預註冊 §3 的資格規則：合計 ≥ 0.70、兩類各 ≥ 0.50），補充 01 的容忍規則並列。兩套判分（`pw_wrapper.regrade_gate`、`second_scorer/score2.py`）各自計算並逐份比對。
- 另報按裁決類型分的錯誤表（`gate_error_table.py`）：本人／別人 × 取消資格／降級／罰時，每類的份數、判對、判錯、cannot_tell、無法解析。9B 與 27B 已有的門檻批回覆也補這張表（機械統計）。
- 對照固定答法：「一律判不影響」40/72＝0.556。

## 執行與紀錄

- 執行程式：`gate_api_descriptive.py`（本檔同一個 commit 提交）。
- 紀錄放本機 `~/dev/ops/redo_runs/pilot_w_20261202/gate_api_<provider>/`（calls.jsonl 含提示全文、完整回應與 usage；不含金鑰），不進 git；結果摘要寫成描述性報告。
- 無法解析、拒答（refusal）與傳輸錯誤照實計入、照實列出，不重跑。
