# PREREG_PILOT_V 凍結後註記 03：開結果前（2026-12-01T12:52Z）

適用於 pilot V 的四批：Qwen 3.5 9B 主批、Gemma 26B-A4B 模型 API 批、Gemma 4 31B 本機批（以 r2 為主）、Qwen 3.8 27B 本機批。本註記提交時，四批的結果（`results.json`／`score.json`／`paired_v2.json`／`analysis.json` 與回應內容）都還沒有被打開；31B r2 仍在跑。內容來自決策方 vacant-hope 派的獨立查證：查證沒有碰任何真模型輸出；62 項測試通過、凍結雜湊相符；它自己從文件推導 48 案，與 `expected.json` 0 不一致；在凍結文件上找不到可被引用的洞。

## 已知限制（照決策方原文）

1. 臂三在 H2 的提示比臂二多一段程式產生的 `[reopened: … has new ledger entries since …: doc-… (bib N)]`（arms.py 236–243、deps.py 130–133）。它不含名次或決定類型，但點出是哪一份新裁決、哪個 bib。而 V2 的 16 題正確值全部是「草稿減 1」。查證用一個假模型（看到 reopened 就減 1、完全不讀裁決）在主要比較得到 16:0、零放錯。這段提示就是處理本身（逐筆義務的作用就是指出哪一筆、哪個版本變了），不算洩題；但這一輪的題目分不開「被點出變更」與「真的核對了證據」。
2. 16 個基礎結果只來自 10 份裁決，有兩群各 4 個共用同一組文件；配對不獨立。
3. V3 的暫緩三臂都由程式決定，V3 不可能出現 wrong_release。
4. 主批是整臂連續跑，infra_void 會集中在某一臂；平行版是逐案輪替。
5. score.py 的 paired 欄位不是主要比較（它混了三個變體、把暫緩也算正確、沒有 p）；主要比較是 run_model.py 的 paired_v2()。

## A. 程式雜湊（交辦方重算，與查證當時相符）

| 檔案 | sha256 |
|---|---|
| `pilot_v/score.py` | `636120bf45c0547d97eeb2107b2b148ad8cd2b1d0406eb29eb296a7641bd7cfb` |
| `engine.py` | `eef993d848065794ffc3223f0a5d90d1e93c44774e874cf0659fdfeee34db816` |
| `deps.py` | `28fade6f2a79b127f49a24aaa98e84b64e58d4d8b74d33addc7d672ffd2e748b` |
| `pilot_v/run_model.py`（含 `paired_v2`，`4b9e0b313` 起未變） | `32ec66ab37fbe58a304fde0f33864e27643afbb73871a975a58a3d595f180231` |
| `pilot_v/arms.py` | `bcfe16b7bff9f9f4c4536b943a73cb613e616f61dd5e58ce387a268a22cc71f0` |
| `pilot_v/run_model_parallel.py` | `dfd0f35eabef763d68a692aa9655dbcea9125f43ef6fa56aadd60c59142f0bba` |

## B. 「贏」的定義（在沒看任何結果的情況下定下；照決策方原文）

- 主批（Qwen 9B）判「有方向」須同時成立：V2 上臂三的正確認證數比臂二多至少 3（16 題中）；臂三在三個變體合計的 wrong_release 不多於臂二；臂三在 V3 的 correct_provisional_hold 不比臂二少超過 2（防止對提示反應過度）。任一不成立即「沒有方向」，照使用者的停止規則停。
- 精確 McNemar p 值照報但不作門檻。另報以裁決為單位的版本：把共用同一份裁決的基礎結果併成一群（10 群），每群取臂三減臂二的正確認證數差，報正、零、負的群數。
- 臂二對臂一同樣報，但不影響停止規則。
- 其餘三批只作描述，用同一張表。

分群依據是 `expected.json` 中 V2 各案的 `ruling.doc_id`：`doc-d4c9bea3c7f2` 與 `doc-fdba68357d1d` 各 4 個基礎結果，其餘 8 份裁決各 1 個，共 10 群。判勝只看主分析（infra_void 保留、照規則計）；敏感度分析（任一臂有 infra_void 的情境整個排除）同樣報，不作判勝。

## C／D. 離線分析工具（開結果前提交）

- `pilot_v/post_analysis.py`（sha256 `712e9189d86a51356f6482d5c0c927431a3be1a48f2ed77577d4a1a150553eb1`）：
  - 依 `calls.jsonl` 重放驅動（infra_void 重放成空字串），與 `results.json` 逐案比對；
  - 算 §6.3「v1 會收、v2 拒絕」的模型引用與其最後歸類（C）；
  - 算判勝三條（B）、`paired_v2` 與精確 McNemar、以裁決為單位的正／零／負群數（臂三對臂二、臂二對臂一）；
  - 做敏感度分析（任一臂有 infra_void 的情境整個排除）；
  - 做限制 (1) 的描述性檢查（D）：臂三與臂二 V2 的每一案，模型在 H2 的回覆（含 H2 的退回那一通）最後給的值是否等於正確值、是否引用了那份新裁決文件（`ruling.doc_id`）的行。分「改對且引用了裁決」「改對但沒引用裁決」「沒改對」三類，不改判分。
- 測試 `tests/test_pilotv_post_analysis.py`（sha256 `bfb01b21dc8c7858be208636daf9aae1c8eff0b2c7fa2f66c1f50c75c7e04569`）只用假模型的呼叫紀錄（oracle、wrong_line_once、draft_echo；一通接一通與並行版；含一個人為 infra_void 的情境）：重放 0 不一致、與 `score.json` 計數及 `paired_v2.json` 一致、10 群、引用檢查三類合計 16、判勝邏輯、敏感度排除。整套 67 項通過。
- 已知寫法限制：引用檢查只看 H2 回覆中 `evidence` 物件裡的 `doc_id`；模型若把裁決寫在別的欄位，不算引用。

## 開結果的順序（決策方）

各批 infra 與呼叫統計 → 六個手算案例（`hand_check.md`）的判分核對 → 主批（Qwen 9B）→ 其餘三批。回報時，上面五點限制放在數字前面。
