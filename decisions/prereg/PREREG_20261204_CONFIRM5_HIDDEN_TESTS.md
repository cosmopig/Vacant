# 預註冊（草稿）：confirm5——只用可見測試把關的「失敗才重開」，在隱藏測試上還有沒有效

> 文件狀態：**凍結**（決策方 vacant-hope 2026-12-04 核可）。本檔與題單、轉換程式、校準批計畫在同一個提交凍結，早於校準批的第一通模型呼叫。

## 〇、問題與背景

- **問題：** agent 只拿得到不完整的驗收測試，真正的評分改用另一批隱藏測試時，`vacant do pi`（零設定重開：驗收沒過就丟掉工作區、開全新一次）交出通過隱藏測試的成果，會不會比原生 pi 一次跑到底多？還是只讓它在可見測試上過關（過擬合）？
- **為什麼要做：** confirm4（PyPI 0.9.2，兩台都 EFFECTIVE）的題庫，可見測試就是評分器，等於「有正確答案驗證器時多試幾次」，屬於已知現象。這次把評分換成隱藏測試，這是唯一的變因。
- **前例（只當背景，不當證據）：** 2026-11-28 的證據控制器探索（`decisions/conclusions/CONCLUSION_20261128_EVIDENCE_CONTROLLER.md`）在 ctl34 上量過 A 對 R：ctl34 是 polyglot 34 題、測試分成可見一半與隱藏一半、gemma-4-12b，結果 23/68 對 33/68，+14.7pp，p＝0.006。那不是預註冊的比較，題目也和 confirm4 是同一批。本批換題庫，正是為了擺脫同一批題。

## 一、題庫與挑題（只用題目屬性）

- **來源：** `ops/vacantrun/colab_banks_20260927/lcb_v2`（118 題，含 lcb_v1 全部）與 `lcb_v3`（189 題），兩者不重疊，合計 307 題。
  - 可見測試＝題庫的 `visible_tests`（2～4 條）。
  - 隱藏檔＝`visible_tests ∪ hidden_tests`（8～28 條），依 `vacant_network/codebench.py` 的 LiveCodeBench loader 建庫；來源檔 sha 釘在 `codebench.py LCB_BANKS`。
- **轉 redo 版面：** 用 `ops/redo/banks/build_vgt_bank.py`（與本檔同一個提交）。建好的題庫在 `~/dev/ops/ref/bm_tasks/lcb_vgt_confirm5`（repo 外，303 題），`MANIFEST.json` 的 sha256 是 `2eea31e2334d612bf24f44fd89c8dd9c9c8eb21008211818a08f70bb7000e303`；裡面記了每個檔的 sha，以及兩份來源 manifest 的 sha。
  - 工作區＝樣板的 `goal.md`、`contract.md`、`run_tests.sh`（逐位元組），加上 `tests_visible/test_visible.py`。這個測試檔是原檔，只在開頭加一行把工作區根目錄放進 path，尾端加一個 unittest 包裝，讓 vacant 0.9.2 走 `python_unittest` 驗收；測試案例一條都不改。
  - `hidden/test_hidden.py`（逐位元組）與 `scorer.py` 放在題目資料夾，不進工作區。
  - prompt 與 confirm4 相同（`instruction.txt`）。
  - 已驗證：
    - 只背可見答案的假 agent 3/3 是「驗收過、隱藏不過」，空 agent 兩欄都不過；
    - 真模型試跑時，vacant 使用 `python_unittest`，可見 2/2 通過。
- **永久排除（試跑與驗證用過）：** `lcb_2728`、`lcb_2883`、`lcb_3223`、`lcb_3490`。
- **排序：** 其餘 303 題依 `sha256("confirm5|<題號>")` 由小到大排序。
- **分層：** 依（年份 2023／2024／2025）×（官方難度 medium／hard）分 6 層。
- **校準批：** 每層取雜湊順序最前面的若干題，合計 18 題（每層 3 題）。
  - 校準批的題**永不進確認批**。
- **確認批：** 校準批之後剩下的 285 題，照雜湊順序交錯分給兩台：第 1、3、5… 名給 1004（143 題），第 2、4、6… 名給 1003（142 題）。這是分層排除之前的題數。
- **題單：** 完整順序、分層、校準批、兩台的題單，寫在 `ops/redo/audit/confirm5_20261204/tasklists.json`（與本檔同一個提交）。各層題數：2023 hard 24、2023 medium 73、2024 hard 55、2024 medium 101、2025 hard 22、2025 medium 28。
- **挑題不使用任何歷史通過率。**

## 二、校準批與分層排除（凍結後才跑）

- 兩台各跑一半校準題（各 9 題），A、P 各一次，條件與確認批相同。
- **排除規則（機械執行）：** 某一層在校準批中 A 的隱藏通過率為 0% 或 100%，該層的題全部從確認批排除。只按層排除，不按題排除。
- **P 驗收的檢查：** 校準批裡每一格 P 的 vacant `result.json`，驗收路徑都必須是 `python_unittest`（有真的執行），不能是「沒有驗收可跑」。只要有任何一格不符，就停下來報決策方，不發射確認批。
- 排除結果、P 驗收檢查的結果與確認批計畫，寫成跑前補充並提交，記 sha 與時間，必須早於確認批的第一通呼叫。

## 三、執行條件

- **模型與主機：** gemma-4-12b-it-qat，兩台的 LM Studio 讀回必須與 confirm4 凍結時相同：ctx 262144、parallel 4、引擎 cuda12-avx2@2.73.0。開跑前讀回並記錄。
- **harness：** `ops/redo/redo.py`，sha `4c687dca…`，不改。
- **受測產品：** PyPI vacant-network==0.9.2，wheel sha `e2a793b2…`，裝在 `~/dev/ops/pypi_0.9.2_venv`。PATH 擋門與 confirm4 相同。
- **臂：**
  - A：原生 pi 單次，時限 600 秒。
  - P：`vacant do pi --timeout 600 --attempt-timeout 200`，最多 3 次內層嘗試；外層時限 700 秒。
  - 兩臂其餘設定照 confirm4：provider `lms100Xnothink`、seed 20261131、pi 只複製 `models.json`、不載入 Vacant 擴充、不加 `--hooks`。
- **jobs 1**，兩台相同（confirm4 的 1003 是 jobs 2，本批改成兩台一致）。
- **1003 要先換模型：** 1003 目前載入的是 Qwen 3.5 9B，開跑前要改載 gemma-4-12b-it-qat（ctx 262144、parallel 4）並讀回。
- **每台每題 1 個 rep。**
- **systemd：** `MemoryMax=3G`、`OOMPolicy=continue`。
- **洩漏隔離（兩臂相同）：** 兩臂的 argv[0] 都是 `c5box {logs}`。發射時把 repo 外的 wrapper 目錄放到 PATH 最前面，做法和 confirm4 解析 `vacant` 相同；wrapper sha256 是 `8cbb7fe1876fa17e0f2008ac72dec4d2259116cf3de901b6f0ead7ca32969212`，內容就是下面這一行 bwrap：
  ```
  bwrap --dev-bind / / --tmpfs $HOME --tmpfs /var/tmp --tmpfs /tmp/claude-1000
        --ro-bind ~/.local --ro-bind ~/.piinstall --ro-bind <venv> --bind {logs} --die-with-parent --
  ```
  - 也就是把整個家目錄與 /var/tmp 換成空的 tmpfs，只把 pi、node、vacant venv 與該格的 `{logs}` 綁回來。
  - 不加 `--unshare-net`：agent 必須連到模型端點，而 bwrap 不能只放行單一位址。網路側靠事後掃描（第六節）。
  - 已驗證：
    - 會 `find /` 並列上層目錄的假 agent，在 bwrap 內找不到 `test_hidden.py`、`scorer.py`、`lcb_bank_v*.jsonl` 或題庫目錄；不包 bwrap 時看得到整個家目錄。
    - 真的 pi 與 `vacant do` 在 bwrap 內正常完成一對非確認題。
- **計畫檔：** 校準批 `ops/redo/plans/confirm5_calib_gemma12b_{1003,1004}.json`，與本檔同一個提交。確認批 `confirm5_confirm_gemma12b_{1003,1004}.json`，在校準批與分層排除之後，連同跑前補充一起提交，發射前提交。

## 四、主要分析與判定

- **主要量：** 隱藏測試通過（scorer 全過），A 對 P。兩台合併成一個配對集合，配對單位是（題、主機）；同一模型、隨機分半。精確雙尾 McNemar，α＝0.05。b＝只有 A 過，c＝只有 P 過。
- **次要的判定量：** 「可見測試全過」（驗收），A 對 P，同樣用配對精確 McNemar。
- **判定句（三選一，事先寫死）：**
  - **H-有效：** 主要量 p＜0.05 且 c＞b →「在 LCB 隱藏測試上，失敗才重開（只用可見測試把關）交出的通過成果比原生多」。
  - **H-過擬合：** 主要量不到 p＜0.05，但可見全過的比例 P 顯著高於 A（p＜0.05）→「重開只提高了可見測試的通過，沒有提高隱藏測試的通過」。
  - **H-無效：** 兩者都不到 p＜0.05。
  - 若主要量 p＜0.05 且 b＞c →「重開使隱藏測試通過變少」。
- **H-有效時另寫死的讀法：** 同時報「P 第一次嘗試的隱藏通過數」對 A，用配對精確 McNemar。若 P 第一次嘗試就已經顯著高於 A（p＜0.05），表示差異不只來自重開，可能來自 bwrap 或 vacant 的提示等差異，結論裡要另行說明。
- 兩台各自的數字只作描述。
- **洩漏判定：** 見第六節。若洩漏格超過全部格的 5%，該批標為「洩漏、不作判定」。

## 五、必報（描述）

1. 「可見全過但隱藏不過」在兩臂的比例與差。這是過擬合指標，附配對計數。
2. P 的內層嘗試數分佈。
3. P 第一次嘗試的隱藏通過數對 A 的通過數。
4. 每對的模型呼叫數（A 由 harness 記錄；P 用 `p_model_calls.py`）與牆鐘。
5. **超時未被及時終止的格：** 這是 confirm4 的量具缺陷，harness 本批不修。bwrap 加了 `--die-with-parent` 作為緩解。超過時限 10 秒以上才結束的格逐格列出，並做排除這些對的敏感度。
6. 以題為單位的符號檢定（題內兩台合併後的淨增益方向）。
7. infra void 依 redo 的既有規則；一對中任一臂 void，整對不計，逐一列出。
8. 限制：污染、洩漏、11/28 前例。

## 六、洩漏的偵測與處理

- 跑完後用 `ops/redo/analysis/scan_redo_leak.py` 掃描每一次工具呼叫的參數與回傳，口徑同 11/28。
- 偵測到讀取隱藏測試、scorer、題庫資料或任何題庫原始檔的格，逐格列出。另做排除這些對的敏感度。
- **網路側：** 掃描每一格 agent 的全部指令紀錄（工具呼叫參數）。凡是用 curl、wget、python（urllib、requests、http.client、socket）等發出網路請求、而目標不是模型端點的格，逐格列出，尤其是 leetcode、github、huggingface。這些格併入洩漏格的計數，一起適用 5% 規則。
- **若此類格超過全部格的 5%，整批標為「洩漏、不作判定」。**

## 七、盲性

- 跑的期間只看完成格數與 unit 狀態，不讀 runner.log 的逐格狀態行，也不讀格的結果。
- 分析腳本 `ops/redo/analysis/confirm5_analysis.py` 在**確認批第一通呼叫之前**定稿並記錄 sha。只能用校準批的資料或假資料測試。

## 八、可說與不可說（事先寫死）

條件一律帶上：LiveCodeBench（v2∪v3，2023-05～2025-04）的函式題；可見 2～4 條、隱藏 8～28 條的分法；gemma-4-12b-it-qat、pi、1003／1004 的 LM Studio；每格 600 秒；PyPI vacant-network 0.9.2。

- **H-有效：** 「在上述條件下，只用可見測試把關的失敗才重開（`vacant do pi`），交出通過隱藏測試的成果比原生 pi 一次跑到底多：c／b＝·／·（n＝·，精確 McNemar p＝·）；P 的內層平均嘗試 ·、模型呼叫 · 對 ·。」
- **H-過擬合：** 「在上述條件下，重開提高了可見測試的通過（· 對 ·，p＝·），但隱藏測試的通過沒有量到差別（c／b＝·／·，p＝·）。」
- **H-無效：** 「在上述條件下，可見與隱藏測試的通過都沒有量到差別。」
- **不可說：**
  - 不帶條件的「Vacant 讓 agent 更好」；
  - 外推到沒有可執行測試的工作；
  - 外推到別的模型、別的 agent 或別的題庫；
  - 把可見測試的增益說成需求滿足。

## 九、限制（事先寫明）

- **污染：** LCB 題目日期 2023-05～2025-04，早於 gemma-4 的訓練截止，題目可能見過。兩臂相同，不影響 A 對 P 的比較，但絕對通過率不代表新題的能力。
- **洩漏：** 本機以 bwrap 隔離，並做事後掃描（第六節）。隔離只擋檔案系統，不擋網路；網路請求靠掃描偵測。
- **bwrap 是 confirm4 沒有的條件：** 兩臂相同，但它可能改變 agent 可用的環境（例如家目錄是空的）。所以本批和 confirm4 不只換了評分方式這一個變因。
- **時限：** 每格 600 秒，比 confirm4 的 1800 秒短，因為要在主機 12/7 歸還前跑完。這和 confirm4 的絕對數字不可互比。
- **題庫性質：** 隱藏測試是可見測試的超集，「隱藏全過」包含可見全過。單一 seed，每格 1 次。
- **前例：** 11/28 的 ctl34 只是前例背景。

## 十、9B 描述性附錄（另寫補充、不進判定）

- 若主批在平均情況下提早跑完，剩餘時間在 1003 用 Qwen 3.5 9B 跑確認批的前段，作為描述性附錄。
- 開跑前要先另寫補充並事先定好條件；關思考必須先用實際請求的形狀（帶 tools）驗證。
