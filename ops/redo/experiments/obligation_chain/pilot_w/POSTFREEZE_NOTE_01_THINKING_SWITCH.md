# pilot W 凍結後註記 01：關思考的開關在三批實驗裡不是同一個

- 性質：凍結（`f8bae98f7`）之後補記的限制與報告要求，不改預註冊原文、提示、執行器、題目或判分。寫這份註記時門檻批正在跑，還沒有看任何結果。
- 決策方：vacant-hope，2026-12-02。

## 事實

- **pilot W（LM Studio 0.4.24.0，1003）**：LM Studio 對 Qwen3.5 不理 `chat_template_kwargs.enable_thinking=false`，實際生效的是 `reasoning_effort: "none"`。凍結前在 1003 用中性短提示實測，只送前者時仍產生 `reasoning_content`（838 字元），加送後者後是 0。執行器兩個鍵都送（`06e49d45c`）；預註冊 §4 已記。
- **pilot V（llama.cpp `llama-server --jinja`）**：執行器送 `chat_template_kwargs.enable_thinking=false`（`pilot_v/run_model.py`），由 llama.cpp 的 Jinja 範本處理。
- **方向 B**：決策方說明當時用的也是 LM Studio 的 `reasoning_effort: "none"`。本註記沒有另外重查方向 B 的紀錄。
- 三者是不同伺服器上的不同開關，即使模型檔相同，「關思考」的實際作用也未必相同。跨批比較時要註明這一點，不要把它們當成同一個條件。

## 報告要求（現在定下）

- 門檻批與主批的每一通，從 `calls.jsonl` 的 `response.choices[0].message.reasoning_content` 機械計算長度（字元數），應為 0。
- 報告列出：每批（門檻批、主批每個種子、每臂）的通數，以及 `reasoning_content` 非 0 的通數；非 0 的通逐通列出（臂、案、交接、call、call_index、長度）。
- 這是描述性紀錄，不改判分、不排除任何通或案。主分析與已定的敏感度分析照預註冊。
- 報告的限制一節寫明上面「事實」三點。
