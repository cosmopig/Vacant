# PREREG_PILOT_V 凍結後註記 02：主批改到 DGX Spark（2026-12-01T09:34Z，第一通模型呼叫之前）

本註記補充 `PREREG_PILOT_V.md`（`940cf1025`）與註記 01（`54fc23fff`），不改任何設計、取樣、計分或判勝規則。

- **原因**：Colab T4（session `redo-ocpv-081713`）08:17Z 配到後一直在編譯 llama.cpp，到 09:30Z 主批（含 gate1 補跑）都還沒有發出第一通模型呼叫。決策方 08:58Z 預先定下規則：「若到 09:30Z 主批（含 gate1 補跑）還沒有發出第一通模型呼叫，就把 Qwen 9B 主批改到 DGX Spark 上跑」。Colab VM 依「先標本地 state、再殺 VM 行程」在 09:31Z 停掉；它沒有產生任何模型輸出。
- **硬體**：gputw.ai DGX Spark 128GB（GB10，arm64），執行個體 `31af14bc…`，機器 #BD67。這台機器同時在跑 Gemma 4 31B 本機批（另一個 server、port 8081、`-np 8`）。主批用自己的 server（port 8082），兩者共用同一顆 GPU，只影響速度，不影響請求參數。
- **伺服器（與主批預註冊相同）**：同一個 `Qwen3.5-9B-Q4_K_M.gguf`，在機器上下載後核對：5,627,044,256 bytes、sha256 `cd76ec205963b3b33350093e6904d9de16c4e666fd104e1f632d25c7f15f2a13`，相符。`llama-server -c 65536 -np 1 -ngl 99 --jinja --alias qwen3.5-9b`。llama.cpp commit `ce94c097…`，以 CUDA 13.0、`121a-real` 編譯（理由見 31B 補充預註冊）。
- **執行器**：主批照凍結的 `run_model.py`（一通接一通），gate1 補跑照凍結的 `gate1/run_gate1.py`；兩者都在**本機**跑，經本機轉發器（替請求加上這台機器專用的 API 權杖與通用 User-Agent）呼叫 Spark 的 HTTPS 埠。`expected.json` 不上機器。轉發器在連線層錯誤（DNS、連線被拒、逾時；不是上游的 HTTP 回應）時，會在自己內部重試最多 600 秒、間隔 5→30 秒，以免本機網路短暫中斷就把呼叫記成 `infra_void`；上游回的 HTTP 錯誤照原樣傳回。加這一層的原因：09:31Z 本機 DNS 中斷約 2 分鐘，同一台機器上的 Gemma 31B 批有 8 通在凍結執行器的 5 次連發重試內都失敗，照規則記為 `infra_void`。
- **順序不變**：先跑 gate1 Qwen 補跑（gate1 預註冊 `11543f518`；第一次 VOID，這是第二次；描述性、非門檻），0 輸出就不跑三臂；三臂途中只看呼叫數，全部跑完才計分。
