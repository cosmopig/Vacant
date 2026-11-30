<p align="center"><img src="https://raw.githubusercontent.com/cosmopig/Vacant/main/docs/assets/vacant-8bit.svg" width="720" alt="VACANT"></p>

<p align="center">
  <a href="README.md">English</a> ·
  <b>繁體中文</b> ·
  <a href="README.ja.md">日本語</a>
</p>

# Vacant

**coding agent 說「做好了」。Vacant 在交到你手上之前，先用你自己的測試檢查一次。**

Vacant 包在 coding agent 外面（pi、Claude Code、Codex、OpenCode，或任何 CLI）。agent 在你專案的副本裡工作；它說做完之後，Vacant 執行你專案自己的測試。沒過就丟掉副本、讓 agent 從頭重做，最多 3 次。你拿到的是第一個通過的版本；都沒過就拿到最好的那一次，並且明講沒有通過。每一次嘗試都寫進一份簽章紀錄。

## 安裝與執行

```bash
pipx install vacant-network          # 需要 0.9.2 以上；用 vacant --version 確認
cd your-project
vacant do claude --prompt "修好 calc.add"                      # 或 pi、codex、opencode
vacant do --cmd 'my-agent {prompt}' --prompt "修好 calc.add"   # 其他任何 CLI agent
```

套件名稱是 `vacant-network`，指令是 `vacant`。（`pip install vacant` 是另一個不相干的專案。）

## 執行時發生什麼事

1. agent 開始前，Vacant 先跑一次你的測試，讓你知道起點。
2. agent 改的是專案的副本，不是專案本身。
3. agent 停下來後，Vacant 先把測試檔與測試設定還原成原本的內容，再跑測試。agent 對測試的修改不算數。
4. 測試通過：結果寫回你的專案。沒通過：丟掉副本，agent 重做（最多 3 次，每次 600 秒，總共 1800 秒）。
5. 你會拿到摘要，以及每一次嘗試（含失敗的）的簽章紀錄：`vacant audit list`。

測試會自動偵測（unittest、pytest、`npm test`；cargo 與 go 為實驗性支援），也可以用 `--check "<指令>"` 指定自己的檢查。沒有測試的專案只跑一次，Vacant 會明講什麼都沒檢查。

| 結束碼 | 意思 |
|---|---|
| `0` | 測試通過，結果已寫回 |
| `40` | 沒有任何一次通過；最好的一次已寫回，並印出第一個沒過的測試 |
| `43` | 無法執行（環境問題或修改衝突）；沒有寫回任何東西 |
| `130` | 被中斷；專案沒有變動 |

## 量到了什麼

我們做了 10 次事前註冊的配對實驗，比較單獨的 `pi` 與 `vacant do pi`，使用本機 gemma-4 模型（12B 與一個 4B 級模型），兩邊的總時間上限相同。

- **10 次裡有 7 次**，有 Vacant 的通過率較高，高出 4 到 18 個百分點。例：34 題 Python 各跑 5 次，從 80/170 變成 103/170。
- **10 次裡有 3 次**沒有量到差別：一次是原本就有 88% 通過，一次只有 9 題，一次是後端很慢、75% 的嘗試時間不夠。
- **代價**：agent 的模型呼叫次數約為 1.5 到 2.2 倍。Vacant 換到的是檢查過的交付，不是速度。

這些數字要和下面幾點一起看：

- 10 次裡有 5 次用的是同一組 34 題 Python，屬於重複量測，不是「對所有題目都有效」的證據。
- 實驗跑的是較早的候選版，交付規則與 0.9.2 相同；0.9.2 本身沒有自己的實驗批次。
- 只有 `pi` 有量測結果。Claude Code、Codex、OpenCode 可以使用，但這裡沒有量。

完整的表格、條件與各批結論：[REFERENCE.zh-TW.md](REFERENCE.zh-TW.md)。

## 它不做什麼

- **只抓得到你的測試抓得到的錯。** 測試沒涵蓋的錯會直接通過。
- **不是安全沙箱。** agent 以你的權限執行。副本防的是意外寫回，不是惡意的 agent。
- **簽章紀錄能看出事後被改過，但擋不住同一台機器上的偽造。** 簽章金鑰是你讀得到的檔案，以你的身分執行的程式（包括 agent）也讀得到。
- **不省運算。** 沒過的嘗試會重做。
- **不會延長單次執行。** 需要超過單次時限的工作會被切斷；這類工作請調高 `--attempt-timeout` 與 `--timeout`。

## 更多

- [REFERENCE.zh-TW.md](REFERENCE.zh-TW.md)：所有旗標、掛鉤模式（照常使用你的 agent）、檔案與紀錄放在哪、接上自己的 agent、當函式庫使用。
- [0.9.2 的已知限制](docs/KNOWN_LIMITS_0.9.2.md)，附重現腳本。
- [CHANGELOG](CHANGELOG.md)

## 授權

MIT
