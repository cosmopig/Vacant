<p align="center"><img src="https://raw.githubusercontent.com/cosmopig/Vacant/main/docs/assets/vacant-8bit.svg" width="560" alt="VACANT"></p>

<p align="center"><a href="https://github.com/cosmopig/Vacant/blob/main/README.md">English</a> · <b>繁體中文</b> · <a href="https://github.com/cosmopig/Vacant/blob/main/README.ja.md">日本語</a></p>

# Vacant

**你的 coding agent 說「做完了」。相信之前，Vacant 先查紀錄。**

Vacant 掛進你的 coding agent，把它的每一步（工具呼叫、讀了哪些檔、改了什麼）記進一份簽章紀錄。
agent 說做完時，Vacant 只看紀錄找「幾乎確定」的問題，在同一個對話裡退回（最多兩輪），不需要你多打一個字。
它**不判斷答案對不對**。**用真模型端到端量過的只有 pi**（`pi --print`）；Claude Code、OpenCode、Codex
的掛鉤運作方式相同，但只用腳本模型驗過。

## 1. 先看它怎麼運作（10 秒，不需要 agent 或模型）

```bash
pipx install vacant-network   # 不是 "vacant"（那是 PyPI 上別人的套件）。Python 3.11+，macOS/Linux
VACANT_LANG=zh vacant demo    # 腳本 agent 沒寫檔就說做完；Vacant 把它退回
```

## 2. 掛進你的 agent

```bash
vacant install                # 找到的每個 agent 各一個掛鉤：pi、Claude Code、OpenCode、Codex
vacant adapters               # 掛鉤在不在？agent 版本相不相容？
```

pi 要用新的套件。裝的是舊的（0.73.1，永遠不會檢查）的話：
`npm uninstall -g @mariozechner/pi-coding-agent && npm install -g @earendil-works/pi-coding-agent`。

## 3. 在專案資料夾裡照常用 agent

```bash
cd your-project && pi         # 或 claude / opencode / codex。Vacant 不記錄 ~ 與 /
```

不需要契約、設定檔、金鑰或環境變數。沒有問題的回合完全不受影響。
**會被退回的**（只有紀錄讓它幾乎確定時）：要求寫的檔不存在（寫到專案資料夾外面、或寫了但是空的，訊息會講明）；說「測試通過」但紀錄裡沒有通過的測試；
失敗的步驟被跳過；你點名的檔從沒被打開；具體數值在任務讀過或跑過的東西裡找不到來源。
**其他的**只寫進給你的交件說明，不會送給模型。寫到專案資料夾外面的檔也會列在說明裡（只記路徑）。

`pi -p` 也會退回。`opencode run` 不行（它在第一次閒置就結束），所以檢查在結束後跑一次、只給你看。
兩者若還有沒解決的項目，都會在 stderr 印一行；`VACANT_QUIET=1` 關掉。

## 4. 看結果

```bash
vacant dashboard --open       # http://127.0.0.1:7790，唯讀；Ctrl-C 結束
vacant adapters               # 「last delivery check」現在應該是時間，不是 never
```

儀表板列出每個專案的每一步紀錄、每次退回、每份交件說明（說明也在
`~/.vacant/trace/projects/<hash>/delivery.md`）。復原：`vacant uninstall` 拿掉掛鉤，
`pipx uninstall vacant-network` 移除套件；`~/.vacant` 裡的紀錄留到你自己刪。

## 誠實邊界

- 它抓的是「說做完了，紀錄卻不是這樣」。每一步都有根據的錯答案，它抓不到。量了什麼、在什麼條件下：[完整 README](https://github.com/cosmopig/Vacant/blob/main/docs/README_FULL.zh-TW.md)。
- pi 與 OpenCode 的互動式 TUI 另外各用小型本機真模型（Qwen2.5-3B，2026-11-29）跑過一次：退回出現在對話裡、交件說明有寫出來
  （pi 還在對話裡印出說明那一行）。Claude Code、Codex 的 TUI 只用腳本模型驗過。小模型被退回後常常改不好。紀錄是可察覺竄改，不是無法竄改；agent 可以刪掉自己的掛鉤。要讓 Vacant
  成為機器唯一的出口，是部署層的事（帳號、ACL、分支保護）。

## 更多

- 交付前跑你自己的可執行驗收：`vacant contract quick --help`，再 `vacant check` / `submit` / `release`（[文件](https://github.com/cosmopig/Vacant/blob/main/docs/README_FULL.zh-TW.md)）。
- 完整 README（架構、量測、研究歷程）：[繁體中文](https://github.com/cosmopig/Vacant/blob/main/docs/README_FULL.zh-TW.md) ·
  [English](https://github.com/cosmopig/Vacant/blob/main/docs/README_FULL.en.md) · [日本語](https://github.com/cosmopig/Vacant/blob/main/docs/README_FULL.ja.md)
- `vacant --help` · [CHANGELOG](https://github.com/cosmopig/Vacant/blob/main/CHANGELOG.md) · [給 AI agent](https://github.com/cosmopig/Vacant/blob/main/AGENTS.md) · MIT 授權
