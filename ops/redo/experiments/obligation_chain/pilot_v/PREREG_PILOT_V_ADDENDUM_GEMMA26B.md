# PREREG_PILOT_V_ADDENDUM_GEMMA26B — pilot V 第二模型獨立小批（凍結 2026-12-01T08:14Z）

狀態：**凍結**（2026-12-01T08:14Z，決策方 vacant-hope 2026-12-01 指示，交辦方在第一通實驗呼叫之前凍結）。本文件**補充、不取代** `PREREG_PILOT_V.md`（凍結 `940cf1025`）。

## 1. 定位

- 這是「第二模型的獨立小批」，和 Qwen 3.5 9B 主批**分開判定、不合併**。
- 停止規則（臂三在 V2 贏不了臂二就停）的判讀**只以 Qwen 主批為準**。本批只是「機制換一個模型是否仍成立」的**描述性佐證**，不單獨觸發或解除停止規則。

## 2. 與主批完全相同的部分（全部不改）

`cases.json`（sha256 `a058abe37aef71a0df16d4957371320d6ad2460d4bbd4500fb2f075433897726`）、`expected.json`（`12843fbee69e5ba4bcbbb59781fdfe6784ca93a943338aecef174a086c330781`）、`prompts/handoff.txt`（`dd8b2521123f1bd75749f5f052e7f5e8780b8cc517b38a36833e5db2bec764a2`）、`prompts/return.txt`（`34367bfa480470fe7c469d3c6dc102f64bb3913a32317a82ee77a8f07f010471`）、`arms.py`（`bcfe16b7bff9f9f4c4536b943a73cb613e616f61dd5e58ce387a268a22cc71f0`）、`run_model.py`（`32ec66ab37fbe58a304fde0f33864e27643afbb73871a975a58a3d595f180231`）、`score.py`。三臂、三變體、48 個情境 × 三臂＝144 次情境；反例同主批只報引擎層；主要比較（臂三對臂二在 V2 的正確認證，配對、精確雙尾 McNemar）、次要描述、判勝規則、追加的「v1 收 v2 拒」描述統計，全部照主批預註冊。

## 3. 只換模型端點

- 端點：gputw.ai「主權模型 API」，OpenAI 相容，base URL `https://models.gputw.ai/v1`；模型 `gemma-4-26b-a4b`（對方標示 256K 上下文）。
- 金鑰：只以環境變數帶入（`run_model.py --api-key-env`），不寫進任何檔案、提交、日誌或提示。
- 取樣（與 Qwen 主批相同的請求參數）：temperature **0.8**、top_p **0.95**、top_k **40**、min_p **0.05**、repeat_penalty **1.1**、seed **20261201**、max_tokens **8192**、`chat_template_kwargs: {"enable_thinking": false}`（關閉思考，對齊 Qwen 設定）。
- 凍結前探測（非實驗、無任何案例內容）：2026-12-01T08:14Z 前以一句「Reply with the single word OK.」、max_tokens 5，分別送出只含 temperature／top_p／seed 的請求，以及含上述全部參數的請求，兩者都回 HTTP 200、`model` 欄位為 `gemma-4-26b-a4b`，共 44 個 token。這只證明參數**被接受**，不證明**被套用**。

## 4. 限制（必寫）

- 雲端代管模型：量化、版本、推論引擎、實際套用的取樣參數都由對方決定，我們無法釘死，也無法讀回。例如若後端是 vLLM，`repeat_penalty` 這個鍵可能被忽略。每次回應的 `model` 欄位與 `usage` 都存在 `calls.jsonl`。
- 與主批是不同模型、不同推論環境、不同時間執行；兩批結果不併表、不合併檢定。
- 同主批：合成資料、單一 prompt、每格一次；交接時間差只製造過時來源，不等於答案有獨立血緣。

## 5. 花費上限與停止

- 花費是使用者的 gputw 餘額，單價未知。上限：總 token（輸入＋輸出，依回應 `usage` 累計）**300 萬**；累計到 **250 萬**就停下執行、回報決策方。
- 遇到 HTTP **402**（餘額不足）就停、照實記錄；不重試、不換金鑰。
- 由本機監看程式讀 `calls.jsonl` 的 `usage` 與 HTTP 狀態，達到條件就停掉執行器；監看不讀任何結果內容。

## 6. 盲性與開封

- 全部跑完才計分；跑的途中只看呼叫數與 token 累計。
- **封存**：Qwen 主批跑完之前，本批的輸出（`results.json`、`score.json`、`analysis.json`、`paired_v2.json`）不開啟、不讀。兩批都跑完後一起開。若 Colab 到 10:00Z 仍租不到，交辦方先報決策方，由決策方決定是否先開本批。
- 執行器跑完會自動寫出計分檔；交辦方在開封前不讀這些檔，只讀 token 與呼叫數。
