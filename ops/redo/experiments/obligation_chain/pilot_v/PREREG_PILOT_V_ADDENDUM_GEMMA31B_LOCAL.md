# PREREG_PILOT_V_ADDENDUM_GEMMA31B_LOCAL — pilot V 第二模型本機小批（凍結 2026-12-01T09:15Z）

狀態：**凍結**（2026-12-01T09:15Z，決策方 vacant-hope 2026-12-01 指示，交辦方在第一通實驗呼叫之前凍結）。本文件**補充、不取代** `PREREG_PILOT_V.md`（`940cf1025`）與其註記 01（`54fc23fff`）。

## 1. 定位

- 這是另一個「第二模型的獨立小批」，和 Qwen 3.5 9B 主批、gputw 模型 API 的 Gemma 26B-A4B 批**分開判定、不合併**。
- 停止規則**只以 Qwen 主批為準**。本批只是「機制換一個較大的模型、在自己釘死的推論環境下是否仍成立」的**描述性佐證**。
- 決策方原話寫的是「Gemma 4 27B」，但 Gemma 4 沒有 27B（官方是 E2B／E4B／12B／26B-A4B／31B）。交辦方提出候選後，決策方選了 31B-it 官方 QAT Q4_0。

## 2. 與主批完全相同的部分（全部不改）

`cases.json`（`a058abe3…`）、`expected.json`（`12843fbe…`）、`prompts/handoff.txt`（`dd8b2521…`）、`prompts/return.txt`（`34367bfa…`）、`arms.py`（`bcfe16b7…`）、`run_model.py`（`32ec66ab…`）、`score.py`。三臂、三變體、48 情境 × 三臂；反例只報引擎層；主要比較（臂三對臂二在 V2 的正確認證，配對、精確雙尾 McNemar）、次要描述、判勝、追加的「v1 收 v2 拒」描述統計，全部照主批預註冊。

## 3. 模型與推論環境（本批釘死的部分）

- 模型：Google 官方 `google/gemma-4-31B-it-qat-q4_0-gguf`，repo revision `59dde24573e7e61570dba08b18a2e1fe246955ed`，檔案 `gemma-4-31B_q4_0-it.gguf`，17,651,001,568 bytes，sha256 `179cfb99212709597eae5929112cfca677e1bbf566178b479ae1da0c4772874b`。在機器上下載後核對大小與 sha（`g31_gguf.json`）。這是 QAT Q4_0，不是 Q4_K_M；與 B／C 用的 `gemma-4-12b-it-qat` 同一種量化方式。
- 硬體：gputw.ai **DGX Spark 128GB**（NVIDIA GB10，arm64，20 核，可租 RAM 113GB；租用時目錄標示 CUDA 13.0；驅動 580.159.03）。執行個體 `31af14bc…`，機器 #BD67，時租 0.7344，`autoStopHours=3`。
- llama.cpp：commit `ce94c097bc2e6d8023728ce9f85de8247264d8b7`，在機器上以 arm64＋CUDA 編譯。第一次用容器內建的 nvcc 12.8 編成 sm_120a，08:49Z 載入時失敗（`no kernel image is available for execution on the device`，sm_120a 的核心不能在 GB10 的 sm_121 上執行），沒有發出任何實驗呼叫。改從 NVIDIA 的 arm64 apt 源裝 CUDA 13.0（nvcc、cudart、cublas、cccl、nvml 的 dev 套件），以 `-DCMAKE_CUDA_ARCHITECTURES=121a-real` 重編同一個 commit（`build13`），09:09Z 編完，09:10Z 載入成功；`nvidia-smi` 顯示 llama-server 佔 GPU 記憶體 47,313 MiB（31B，8 個 slot）。
- 伺服器：`llama-server -m … --alias gemma-4-31b-it-qat-q4_0 -c 262144 -np 8 -ngl 99 --jinja --api-key-file …`，每個 slot 的上下文為 32,768（足夠容納提示＋max_tokens 8,192）。
- 取樣（與 Qwen 主批相同的請求參數）：temperature 0.8、top_p 0.95、top_k 40、min_p 0.05、repeat_penalty 1.1、seed 20261201、max_tokens 8192、`chat_template_kwargs: {"enable_thinking": false}`。

## 4. 並行（決策方要求：估計超過 2 小時就開到總吞吐量最大）

- 凍結前測速（非實驗、不用任何案例內容）：合成的約 2,500 token 提示（每通開頭不同、避開快取），max_tokens 160，取樣參數同上。並行 1／2／4／8 各跑 2 輪，結果在 `bench.json`。以總吞吐量（每分鐘完成的請求數，兩輪）比較：並行 1＝4.16／4.01；2＝6.04／5.67；4＝4.98／5.98；8＝8.37／7.55。並行 1 時單通約 14.7 秒（prefill 約 680 tok/s、decode 約 11.1 tok/s）。測速用的是 31B；Qwen 27B 沿用同一個並行數。
- 選定 **並行數 8**（伺服器 `-np 8`、執行器 `--workers 8`）。理由：並行 8 的總吞吐量最高（約為並行 1 的 1.9 倍）。依 gputw 模型 API 批的實際呼叫數（432 通）估算，一通接一通約要 1.8 小時，並行 8 約 55 分鐘；同一台機器之後還要跑另一批較大的模型，總時程會超過 2 小時，所以照決策方「開到總吞吐量最大」的要求選 8。
- 執行器用 `run_model_parallel.py`（`c750e19c5`，sha256 `dfd0f35eabef763d68a692aa9655dbcea9125f43ef6fa56aadd60c59142f0bba`）。它不改 `run_model.py`／`arms.py`，以（臂, 案）為獨立工作單元交給 8 個執行緒，逐案輪替三臂；在決定性的假模型下，與一通接一通的 `run_model.py` 逐位元相同（`tests/test_pilotv_parallel.py`，三種 stub）。

## 5. 資料位置（決策方要求：答案鍵不上機器）

- 機器上只放公開內容：GitHub 上的 llama.cpp、HF 上的公開 GGUF、一個只用於這台機器的隨機 API 權杖（`--api-key-file`，跑完隨機器刪除）。不放任何使用者金鑰、`expected.json` 或其他私有檔。
- 執行器在**本機**跑，透過 gputw 的 HTTPS 連接埠呼叫機器上的 llama-server；`expected.json` 只在本機讀。`calls.jsonl` 直接寫在本機。

## 6. 限制

- 伺服器端並行時，即使 seed 固定，取樣結果也不保證與一通接一通逐位元相同（批次組成會影響數值）；同一個 GGUF 換硬體也不保證逐位元相同。
- 與主批、Gemma 26B 批是不同模型、不同推論環境、不同時間執行：結果不併表、不合併檢定。
- 同主批：合成資料、單一 prompt、每格一次；交接時間差只製造過時來源，不等於答案有獨立血緣。

## 7. 花費、放棄與收尾

- gputw：決策方 2026-12-01 取消 60 的上限，改為餘額剩 10 以下就收尾、刪機器。機器時租 0.7344（美元計價；實測約每小時扣新台幣 24.6）。
- 27B（現為 31B）下載或載入的問題若超過 30 分鐘沒解決，就放棄本批並照實記錄，不拖住主批。
- 跑完立刻刪除執行個體，確認 `/instances` 回到空清單，回報實際扣款（餘額差）。

## 8. 盲性與開封

- 全部跑完才計分；跑的途中只看呼叫數與 token。執行器跑完會自動寫出計分檔，開封前不讀。
- 四批（Qwen 9B 主批、Gemma 26B API 批、本批、Qwen 3.8 27B 本機批）都跑完後一起開，四批分開列。
