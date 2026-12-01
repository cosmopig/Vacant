# PREREG_PILOT_V 凍結後註記 01：硬體（2026-12-01T08:21Z，第一通模型呼叫之前）

本註記補充 `PREREG_PILOT_V.md`（凍結 `940cf1025`），不改其中任何設計、取樣、計分或判勝規則。

- **硬體改為 Colab T4 16GB**（預註冊寫的是 L4）。原因：L4 申請在 08:04Z 與 08:17Z 兩次都是 Service Unavailable；08:17Z 退一步試 T4，配到 session `redo-ocpv-081713`。
- 決策方 08:13Z 前後的指示：「L4 租不到可改試 T4（9B Q4 放得下），機型照實記錄」。之後另指示可改用 gputw.ai RTX 3090，並規定「若 Colab 先配到而 gputw 還沒開好，就用先好的那一邊」。Colab T4 先配到，當時 gputw 沒有建立任何執行個體，因此 gputw 取消、未租用。
- 其餘不變：同一個 GGUF（sha256 `cd76ec20…`，在 VM 上下載後核對大小與 sha）；llama.cpp 編譯時 CUDA 架構為 `75;89`，含 T4 的 sm_75；伺服器參數 `-c 65536 -np 1 -ngl 99 --jinja`；取樣參數不變；同一台 VM 先跑 gate1 Qwen 補跑，0 輸出就不跑 pilot V。
- llama.cpp 用的是 VM 上 clone 當下的 HEAD，commit 記在 `llamacpp_commit.txt`，結果抓回後照實報告。它可能不等於 gate1 第一次 VOID 那次的 `ce94c097`。
- 影響：T4 比 L4 慢，只影響牆鐘時間。同一個量化檔在不同 GPU 與 llama.cpp 版本上，取樣結果不保證逐位元相同；這原本就在「不宣稱與 B 的 LM Studio 環境逐位元相同」的限制之內。
