# PREREG_PILOT_V — 義務鏈 pilot V（凍結 2026-12-01T08:00Z）

狀態：**凍結**（2026-12-01T08:00Z，決策方 vacant-hope 2026-12-01 核可後由交辦方凍結；第一通模型呼叫之前提交）。看過任何模型結果後，提示詞與執行器不再修改，也不把修改後重跑充當原結果。

## 1. 設計與樣本

三臂完全照 `arms.py`：

- **臂一 `arm1_final_only`**：H1 只交接列、不要求核銷項目；H2（發布前最後一次）給完整檢核表。
- **臂二 `arm2_checklist_each_handoff`**：H1、H2 都給完整檢核表；每次交接從新紀錄開始，不記得哪一列／哪版已查過。
- **臂三 `arm3_obligations`**：義務由驅動程式持有，綁結果、版本與依賴集合；每次交接先跑 rule B，只問 open／reopened 項目並列出 kept 項目，reopen 理由進提示。

三個變體：**V1** 文件不變；**V2** 兩次交接之間出現另一車手的 DSQ／relegation，且 H2 文件可得；**V3** 同一份 communique 被扣住，但 stage ledger index 列到它，合理結果是值以 `provisional` 交出、認證暫緩。反例 16 個：同一已抓取頁面上的錯誤行，舊 `can_discharge` 會收、`can_discharge_v2` 應拒。

主樣本為 16 個基礎結果 × 3 變體 × 3 臂＝**144 次情境**；每情境 H1/H2 各一次交接。決策方設計另加反例 16 × 臂二與臂三。**反例（決策方裁決 (a)）**：現行 `Driver.run()` 只迭代 `cases["cases"]`，反例 16 個不跑模型，只報引擎層結果（`can_discharge_v2` 拒絕 16/16、舊 `can_discharge` 會誤收 16/16），不宣稱臂二／臂三的反例模型結果；不動 #131 的 `arms.py`。

## 2. 模型、環境與取樣

只用主模型 Qwen 3.5 9B，與 gate1 相同：`Qwen3.5-9B-Q4_K_M.gguf`，sha256 `cd76ec205963b3b33350093e6904d9de16c4e666fd104e1f632d25c7f15f2a13`。伺服器是 **llama.cpp server，不是 LM Studio**；即使量化檔相同，也不宣稱與 B 的 LM Studio 環境逐位元相同。思考模式關閉，請求送 `chat_template_kwargs: {"enable_thinking": false}`，伺服器是否照實套用依回應與紀錄照實記。

取樣：temperature **0.8**（B 未設；推定 LM Studio 預設 0.8，未能讀回）、top_p **0.95**、top_k **40**、min_p **0.05**、repeat penalty **1.1**、seed **20261201**、max_tokens **8192**。每次呼叫是單一 user 訊息。傳輸錯誤最多重試 4 次；仍失敗該次回空字串並記 `infra_void`，不中斷整批。

## 3. 呼叫數、成本與紀錄

三臂在每一次交接的模型呼叫配額相同：每個結果每次交接 1 次；每個結果最多 1 次退回，退回至多增加 1 次。也就是每臂基本 48×2＝96 次，退回預算最多另 48 次；三臂配額相等，實際退回數照實分列。提示 token 三臂本來就不同，不作成相等，照 endpoint usage 與驅動程式 whitespace token 兩種口徑照實報告。

每一次模型呼叫 append 到 `calls.jsonl`：臂、case、handoff／呼叫序號、完整 prompt sha256、完整請求參數（不含金鑰）、完整回應 JSON、回應文字、usage、牆鐘與時間戳。另存 `results.json`、`score.json`、`paired_v2.json`、`analysis.json`、`run_manifest.json`；manifest 記全部參數、`cases.json`／`expected.json`／`arms.py`／`score.py`／`prompts/*` 等 sha256、端點回報模型 id、開始結束時間。

## 4. 主要比較與判勝

**主要比較**：臂三對臂二，僅看 V2 的「正確認證」數；同一 `base_id` 配對，分成兩者都對、只有臂三對、只有臂二對、都不對，並報精確雙尾 McNemar p。正確認證＝`certified` 且值等於 key。

**次要、描述性**：V1 臂二／臂三相對臂一的多餘重查成本；V3 合理暫緩率；各臂錯放數；呼叫數與 token。合理暫緩與錯誤暫緩分開算；V3 中 `correct_provisional_hold` 也單獨列出，不把「有暫緩」與「暫緩且值對」混為一談。

**判勝**：在同一批必交結果裡，臂三有沒有比臂二多交對的、又沒有多放錯的。樣本小，結論只分「有方向」「沒有方向」；報方向與精確 p，不把 p 值包裝成實務效果、穩定性或一般化結論。

**停止規則**：臂三在 V2 贏不了臂二就停止這條線；不擴大樣本硬湊，也不轉向世界式架構。


## 6. 凍結時補充（決策方 2026-12-01）

1. **提示 token 是事先已知差異**：#131 審查時以 stub 量到三臂提示 token 為臂二＞臂三＞臂一。呼叫配額相等，token 不相等。結果表逐臂列出 token（endpoint usage 與 whitespace 兩種口徑）。主要比較（臂三對臂二）中臂三的 token 較少；這對解讀有利，但仍照實列出，不作調整。
2. **執行順序與盲性**：同一台 Colab L4 VM 上，先跑 gate1 的 Qwen 補跑（gate1 預註冊 `11543f518`；第一次因交辦方腳本錯誤 VOID、0 輸出，這是第二次；結果仍為描述性、非門檻），以確認服務正常。gate1 補跑若 0 輸出就不啟動 pilot V。接著依序跑三臂。三臂跑的途中只看完成的呼叫數，不看任何逐臂結果；全部跑完才計分。
3. **追加的描述性統計（從主樣本原始輸出算，不改驅動）**：逐臂計算模型提出的引用中，屬於「指標存在、版本對，但被引用的那一行不支持主張」的筆數，也就是 `engine.can_discharge`（v1）會收、`engine.can_discharge_v2` 拒絕的引用。並列出這些被拒之後，該筆結果最後落在五類結果中的哪一類。這用真實模型行為回答反例想問的事；只描述，不進判勝。

## 5. 限制與預算

限制：交接時間差只製造過時來源，不代表答案有獨立血緣；資料是合成的；單一模型、單一 prompt 版型、每格一次，不能估計跑間變異或推廣到其他模型／提示。

輸入凍結值：`cases.json` sha256 `a058abe37aef71a0df16d4957371320d6ad2460d4bbd4500fb2f075433897726`；`expected.json` sha256 `12843fbee69e5ba4bcbbb59781fdfe6784ca93a943338aecef174a086c330781`；`prompts/handoff.txt` sha256 `dd8b2521123f1bd75749f5f052e7f5e8780b8cc517b38a36833e5db2bec764a2`；`prompts/return.txt` sha256 `34367bfa480470fe7c469d3c6dc102f64bb3913a32317a82ee77a8f07f010471`。

預算：Colab 第一帳號 L4；這一輪連同 gate1 上限 **15 個運算單元**。沒有直接 API 費用就照實寫無直接 API 費用，不自行估算不存在的費用。
