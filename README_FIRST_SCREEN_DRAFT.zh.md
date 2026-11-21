<!-- 提案檔：README.md 首屏草稿（中文）。尚未套用到 README.md；英文／日文等使用者看過再做。 -->

# Vacant

**讓 coding agent 在你專案的副本裡做事，用你專案自己的測試驗收；沒過就丟掉副本重來（最多 3 次）。通過就交那一次；都沒過就交回測試過最多的那一次，並明講測試沒有全過。**

```bash
pipx install vacant-network
cd your-project && vacant do pi --prompt "修好 calc.add"     # 也支援 claude／codex／opencode，或 --cmd '任何 CLI {prompt}'
```

- 驗收是專案自己的：unittest／pytest（用專案的直譯器與 `.venv`）、`npm test`、cargo、go，或 `--check "<指令>"`。
- 測試檔與測試設定（`conftest.py`、`pytest.ini`、`package.json` 等）在驗收前還原成開始時的樣子，agent 改了也不寫回、會列出來。
- 每一次嘗試（含沒過的）都簽進可離線重驗的紀錄：`vacant audit list`。
- 沒有測試的專案：只跑一次，並明講「什麼都沒檢查」。

## 量到了什麼（條件要一起講）

兩批預註冊、互相獨立的配對實驗（polyglot Python 34 題 × 5 次，原生 pi 一次跑到底 對 `vacant do pi`，同樣 1800 秒）：

| 批 | 機器 | 原生 pi | `vacant do pi` | 只有原生過／只有 Vacant 過 | p |
|---|---|---|---|---|---|
| confirm1 | 1003，llama.cpp 2.73.0 | 89/170 | 105/170 | 13／29 | 0.0195 |
| confirm1c | 1004，llama.cpp 2.46.0 | 80/170 | 103/170 | 6／29 | 0.000117 |

1003、1004 是兩台各一張 RTX 3090、用 LM Studio 跑本機模型（gemma-4-12b-it QAT）的機器；推論引擎版本如表。

預註冊允許的說法（逐字）：

> 在這 34 題、pi、gemma-4-12b（1003，llama.cpp 2.73.0）、同樣 1800 秒上限下，用產品指令 `vacant do pi`（零設定重開模式，本機已安裝 Vacant 的 pi 擴充）交出通過的成果，比原生 pi 一次跑到底多（數字、P 的內層平均嘗試數一起講）

> 在這 34 題、pi、gemma-4-12b（1004，llama.cpp 2.46.0）、同樣 1800 秒上限下，用產品指令 `vacant do pi`（零設定重開模式，本機已安裝 Vacant 的 pi 擴充）交出通過的成果，比原生 pi 一次跑到底多（數字、P 的內層平均嘗試數一起講）

- P 的內層平均嘗試數：2.006（confirm1）、1.941（confirm1c）。模型呼叫比原生多（平均 65.9／62.0 對 48.2／38.3）：換到的是交付率，不是省算力。
- 這是 **0.9.2 之前的重開模式程式碼、在 unittest 路徑上**量的；P 臂同時裝了 Vacant 的 pi 擴充，增益不能單獨歸給重開。
- 產品指令的真模型數字**只有 pi**。OpenCode 正在量的是實驗 harness 裡的重開機制，不是 `vacant do opencode`；claude、codex 沒有真模型數字。
- **pytest、npm、`--check` 路徑目前沒有任何真模型數字。** 沒用過且有難度的題（Python、JavaScript）正在量，結果出來前不寫。
- 不可以讀成「Vacant 讓 agent 更好」，也不能外推到別的模型、題庫或沒有可執行測試的工作。

## 它不做什麼

- 不判斷答案對不對：測試沒涵蓋的錯，它看不到。測試讀的資料檔、被測試 import 的輔助模組，agent 改得動。
- 不是沙箱：agent 以你的權限執行。副本隔離防的是誤寫回，不是惡意 agent（`node_modules` 會在嘗試期間設成唯讀並比對，被改就停下、不寫回）。
- 不省錢、不加速：沒過就重來，模型呼叫會變多。
- 不延長單次執行：每次嘗試預設最多 600 秒（總共 1800 秒）。需要單次跑更久才做得完的任務會被切斷，重來也一樣撞上限（在 9 題有難度的 Python 題上，內層嘗試有 63% 撞到）。這類工作用 `--attempt-timeout`（單次）與 `--timeout`（總共）調高。
