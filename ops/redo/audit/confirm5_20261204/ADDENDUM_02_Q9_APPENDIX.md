# confirm5 跑前補充 02：9B 描述性附錄（第一通 9B 呼叫之前提交）

- **性質：** 跑前補充。凍結的預註冊 `decisions/prereg/PREREG_20261204_CONFIRM5_HIDDEN_TESTS.md` 與跑前補充 01 原文不改。
  本檔把預註冊第十節「9B 描述性附錄」落地，並記下偏離。
- **決定：** 決策方 vacant-hope，2026-12-04。
- **與主分析的關係：** 只作描述，不檢定，不進判定，也不影響主分析。主批的判定只依預註冊第四節與跑前補充 01（gemma-4-12b，兩台合併）。

## 1. 偏離

- **主機：** 預註冊第十節寫的是 1003，實際改在 1004 跑。原因是 1004 的主批先跑完了：14:47:53Z 結束，286/286 格齊全，unit 結果 success。1003 的主批照常在跑，不受影響，兩台是不同機器。
- **模型：** Qwen 3.5 9B（`qwen/qwen3.5-9b`），在 1004 的 LM Studio 載入。
  - 讀回：ctx 131072、parallel 4、引擎 `llama.cpp-win-x86_64-nvidia-cuda12-avx2@2.73.0`。
  - gemma 已卸下。ctx 與 gemma 主批不同（262144），這不是比較條件。

## 2. 題目與條件

- **題目：** 同一份確認批 285 題（`tasklists.json` 的 `confirm_pool`），照 `sha256("confirm5|題號")` 的雜湊順序從頭跑。
- **其餘條件與主批相同：** 兩臂（A 單次 600 秒；P `vacant do pi --timeout 600 --attempt-timeout 200`，外層 700 秒）、jobs 1、c5box（bwrap）、PyPI 0.9.2 venv、`MemoryMax=3G`。
  - harness 是 `ops/redo/redo.py`，sha `4c687dca…`，與主批相同。
- **計畫：** `ops/redo/plans/confirm5_q9appendix_1004.json`，與本檔同一個提交。
- **截止：** 2026-12-06 16:00Z，與主批相同，用另一個計時器停 unit。照雜湊順序從頭跑，跑多少算多少，只分析兩臂都完成的對。

## 3. 關思考與記錄代理（每一通都記）

- **全程經代理：** pi 的 provider 是 `c5q9probe`，指向本機記錄代理 `127.0.0.1:18091`。
  - 代理是 `~/dev/ops/c5_9b/recproxy.py`，sha256 `bb750f7f…`，在 repo 外；只綁 127.0.0.1，上游位址從環境變數讀，不寫進任何檔。
  - 這一跑用的 pi 設定（`~/dev/ops/c5_9b/piagent/models.json`）**沒有直連 1004 的 provider**。代理掛了，請求就連不上，該格會成為 infra void，不會繞過代理。
  - 模型設定是 `samplingParams.reasoning_effort: "none"`。
- **跑前驗證**（實際的請求形狀：真的 pi、帶 tools，經同一個代理）：
  - 用非確認題 `lcb_3490` 跑 A、P 各一次（2026-12-04 14:49–14:52Z）。
  - 共 33 通 chat/completions：全部帶 tools，`reasoning_effort` 全部是 `none`，reasoning 長度大於 0 的有 0 通，`completion_tokens_details.reasoning_tokens` 全部是 0，`finish_reason=length` 有 0 通，HTTP 全部 200。
  - 驗證紀錄在 `~/dev/ops/redo_runs/confirm5_q9_meta/`（`proxy_precheck.jsonl`、`precheck.log`）。
- **正式跑：** 代理另寫一份 `proxy.jsonl`。跑完先報四個數：總通數、reasoning 長度大於 0 的通數、`finish_reason=length` 的通數、沒帶 tools 的通數。
  - **只要有任何一通 reasoning 大於 0**，那一跑就標「設定未達成」，照實列出，不刪資料。

## 4. 要報的描述（不檢定）

- 隱藏通過的 A／P 四格表：兩臂都過、只有 A、只有 P、都沒過。
- 各臂「可見全過、隱藏不過」的比例。
- P 的內層嘗試數分佈、模型呼叫數、牆鐘、infra void、超時沒有被及時終止的格。
- **不可說：**
  - 9B 對 12B 的能力比較；
  - 把附錄當成主分析的重現或反證；
  - 任何檢定或判定句。

## 5. 盲性事件（照實記錄）

- 14:47Z 確認 1004 主批結束時，我執行了 `tail -2 run_confirm_1004.log | cut -c1-60`。最後一行露出 runner 對 1004 單台的狀態字（「EFFECTIVE」，被截斷）。沒有讀到逐格結果。
- 分析腳本 `confirm5_analysis.py`（sha `419d55b9…`）在第一通確認批呼叫之前就已定稿並提交，所以主分析的方法不受影響。
- 這件事也記在 `confirm5_meta/launch.txt`。
