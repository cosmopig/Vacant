# 局部修復 Pilot 預註冊附註（DRAFT，一頁）

> **狀態：DRAFT（草稿，尚未簽字凍結，不得據此發射任何實驗或真實 agent）。**
> 依附主預註冊草稿 `decisions/prereg/PREREG_DRAFT_20261129_LOCAL_REPAIR.md`；對應計畫檔 `ops/d2/plans/repair_pilot_qwen9b.json`、12 組凍結教材（`manifest_sha256`: `b5926fb3e45cbe9eec33cac259bdce37895007d5f5cf5ba9e9ba13eb7c0922f8`，A/B/C 各 4 組、每組 15 欄，見 `ops/redo/audit/repair_pilot_materials_20261129/README.md`）與雙機對齊稽核 `ops/redo/audit/repair_pilot_plan_20261129/host_alignment.json`。

---

## 一、Pilot 的唯一目的與禁用宣告

- **唯一目的**：在 12 組 × 2 份共享初稿（24 配對格；兩台各跑 6 組、每類 2 組）上，(1) **淘汰明顯無效的機制**，(2) **量測組間變異（SD）**以決定正式批次組數，(3) **量測每格 token 與牆鐘花費**以校準正式批次的固定等預算上限 `B_cap`（暫定試跑上限 `1,500,000` token），並抽核真實模型輸出上的評分器效度。
- **不作任何成效主張**：12 組對 10pp 效果的檢定力僅 0.12–0.35（95% 區間全寬 24–42pp）。**本 pilot 禁止計算或發表推論性 p 值，禁止宣告任何臂「有效」「顯著優於」「無差異／等價」，亦不得將這 12 組併入正式確認批次。**
- **雙機版本差異的處置（決策方裁決）**：`host_alignment.json` 記錄的 4 項 LM Studio v1 build-default 差異**不同步、不改版本**，照實保留在計畫 `alignment` 欄；因每一個（組、rep）配對格的五臂都綁在同一台主機，臂間比較不跨版本，pilot 仍須另報分台（1003／1004）描述數字。
- **等預算截止（決策方書面核可）**：本 pilot 採「回合邊界截止＋記超支」，不實施單輪中硬切；報告每臂每格實際 token 與超支量，任一臂平均超支 `>10%` 時標示「預算不等」。**正式批次發射前待辦：補單輪硬切。**

## 二、只報描述（固定欄位，全部指派格進分母）

按「全體 24 格」與「A／B／C 三類分層」只報以下描述統計（臂代號 `S` 在 `run_expT.py` 中對應 `"TB"`）：
1. **整份全對數**：各臂（A、S、L、R、F）整份 15 欄全部答對的格數與組加權比例，以及組間配對差 `L − S`、`L − R`、`L − F` 的實測組間 SD（供正式批次檢定力計算，不作檢定）。
2. **修復／損壞帳（相對共享初稿 `c0`）**：各臂逐行轉移計數——修復行數（`B→C` 空白修對、`W→C` 有填錯修對）、損壞行數（`C→W/D` 對改錯或刪、`B→W` 空白改錯）、錯改另一錯（`W→W'`）與不變（`C→C`、`W→W`、`B→B`）；另報 M1 判定器標記比例與旗標內錯率。
3. **鎖行攔下的越權改動數**：L 與 R 在 `row_lock.json` 記錄的越權改動／刪除嘗試總行數、涉及格數（分輪分型別 `modified_value`/`modified_format`/`deleted`），以及鎖行還原失誤數（必為 0）。
4. **各臂 token 與花費**：每臂每格 `c0`、修復輪、總 token（`input + cache_creation_input_tokens + cache_read_input_tokens + output`）之平均／中位／P75／P90／最大、`B_cap` 截止格數與單輪超支量，以及牆鐘秒數。

## 三、事前寫定的淘汰條件（任一觸發即淘汰，不可硬進正式批次）

以下條件於發射前鎖定，按 24 格完整分母（不含依 B4/B61 判定的 `infra_void` 整對）機械判定：

1. **條件 E1（L 對 S 整份全對數門檻）**：L 的整份全對數不高於 S（`full_report_success_count(L) <= full_report_success_count(S)`）⇒ **淘汰 L，不進正式批次**。
2. **條件 E2（L 修復／損壞帳淨值門檻）**：L 的損壞行數多於修復行數（相對共享初稿 `c0`：`C→W/D + B→W > B→C + W→C`）⇒ **淘汰 L，不進正式批次**。
3. **條件 E3（L 有填錯行修復率與判定器／鎖行底線，承接預註冊草稿 §六）**：
   - L 對有填錯行的修復率（`W→C` ÷ 被標有填錯行數）`< 10%`，**或**三類題組平均無答案判定器（M1：`D1 ∨ D2 ∨ D3`）旗標內錯率 `< 30%` ⇒ **不以現行 M1 機制進正式批次**；
   - L 或 R 任一格出現鎖行還原失誤（未標行與 `c0` 不符 > 0）⇒ **屬 harness 缺陷，立刻停案修程式、本批作廢**。
4. **條件 E4（R 臂機制對照：判定器須勝過同數隨機挑行）**：L 的整份全對數不高於分層隨機同送行數對照 R（`full_report_success_count(L) <= full_report_success_count(R)`），**且** L 的有填錯行修復數不高於 R（`W→C(L) <= W→C(R)`）⇒ 現行無答案判定器（M1）未提供勝過隨機挑行的訊號，**淘汰現行 M1 判定器，不進正式批次**。
5. **條件 E5（F 臂機制對照：回饋閉環須勝過首輪同表示）**：首輪即給同規則標籤定位片段與欄位規格的 F 臂，其整份全對數高於或等於 L（`full_report_success_count(F) >= full_report_success_count(L)`），**且** F 的總 token 花費不高於 L（`total_tokens(F) <= total_tokens(L)`）⇒ 改善來自首輪輸入表示而非多輪局部修復閉環（見預註冊草稿 §九.3），**淘汰多輪局部修復回饋閉環，不進正式批次**（改走單輪輸入表示路線）。

## 四、發射前檢查清單（硬擋門，全部勾選並去 DRAFT 始可發射）

- [ ] **程式碼必修擋門（審讀發現，未修禁跑冒煙與 pilot）**：
  1. 封堵 `run_expT.py:176-177`／`expT_feedback.py:1716-1722` 的答案外洩：現況會把 `manifest.json` 內答案衍生的 `claim["field_spec"]`（含 `Traded as` 股票代號、`ISIN` 碼及每題 `period`/`scale`/`currency`/`precision`）直接印進 L／R／F 提示；須改為只讀無答案抽象欄位規格（`plan.field_specs`／`DEFAULT_FIELD_SPECS`），並補單元測試鎖死；
  2. 修復 `run_expT.py:624` 的 `bwrap_netns` 白名單底線問題：`own_host` 須比照 `host_for()`（`:343`）將 `set_A01`..`set_C04` 的 `_` 轉為 `-`，否則 `sockfwd.py` 會 403 擋掉所有來源頁；
  3. 等預算已依決策方書面核可採 pilot「回合邊界截止＋記超支」；每臂每格報實際 token 與超支量，任一臂平均超支 `>10%` 標「預算不等」。正式批次發射前仍須補單輪中 `B_cap` 即時硬切；修改提交後更新計畫檔 `prereg.code_sha256`。
- [ ] **雙機對齊與設定核簽**：發射前重跑 `GET /api/v0/models` 與 `GET /api/v1/models` 確認 1003／1004 皆僅載入 `qwen/qwen3.5-9b`（`ctx=65536`、`parallel=2`、`flash_attention=true`、`offload_kv_cache_to_gpu=true`），核對 `~/dev/ops/agentcfg/repairpilot/models.json` 與 `extensions/vacant.ts` sha256，並由決策方確認 `host_alignment.json` 記錄之 4 項 `v1` LM Studio 版本預設差異（`context_checkpoints` 等）是否可接受或須先同步版本。
- [ ] **自我測試（零模型呼叫）**：`pytest tests/test_local_repair.py tests/test_expT.py`（含新增防洩與底線白名單測試）、`expT_feedback.py check-ks1`、`expT_b36_spec_test.py`、`expT_b53_spec_test.py`、`expT_b54_test.py`、`expT_b55_spec_test.py`、`expT_b61_test.py`、`expT_ctx_test.py` 全過；核對 `repair_pilot_materials_20261129` 有效性稽核通過（`passed: true`）。
- [ ] **負控制（斷網沙箱與資源）**：跑 `ops/d2/netns_selftest.py`（N01–N18＋P01–P04，22/22 全過、白名單攔 9 筆）；對兩台正式 root 各跑 `ops/d2/sandbox_negctl.py --formal-shape`（N1–N10 全過，確認 `/`、`/tmp`、`~` 為 `tmpfs`，留存遮罩 `/proc/self/mountinfo`）；確認 `df -h /` 可用 ≥ 4 GB、`ulimit -f 1048576`（1 GiB）、`VACANT_HOOK_NO_GC=1` 與 `_disk_guard` 啟用；每台 root 跑完評分前重跑事後正式負控制（B56(2)(d)／B58(2)）。
- [ ] **冒煙測試（真 `pi` 經 `bwrap_netns` 沙箱、每臂各 1 格）**：以隔離冒煙 root（不污染 12 組 pilot 結果）使用真 `pi` 經 `bwrap_netns` 沙箱跑通 **A、S（`TB`）、L、R、F 每臂各 1 格**；驗收 `net_blocked.jsonl` 0 筆誤擋來源頁、出口對 `access.jsonl` 吻合（B54）、B25 補回頁＝0、`row_lock.json` 鎖行 0 失誤、L／R／F 的 `prompt.txt` 無任何答案值外洩且過 KS-1、`feedback_chain.ndjson` Ed25519 驗證全過、`cell.json` 記錄 `VACANT_HOOK_NO_GC=1` 與 `token_budget`；最終提交前過 `~/dev/ops/ctl/leakcheck.sh` 並獲決策方與審查方簽字。

---

## 五、第一批（2026-11-29 02:19–02:56Z）作廢

- **作廢範圍與性質**：第一批 12 組 × 2 份 `c0` 初稿及其後續臂結果全部設定作廢。原因：兩台在上下文 65,536 下發生大量 `Context size has been exceeded`；`pi` 的 bash 工具對超過 50 KiB 的輸出去頭留尾，agent 多輪重讀後耗盡上下文，造成大量整份或部分空白初稿。**本批不回答任何預註冊問題，不計算成效、淘汰條件或推論統計；只作描述性紀錄與機制診斷。**
- **紀錄保存**：兩個第一批 run root、執行 log、凍結教材與所有中間檔全部保留，不刪改、不覆寫；後續重發必須使用新的 run root。
- **作廢決定時間**：2026-11-29 約 02:30Z。決策方裁決為讓已在跑的批次跑完、不中途停；02:56Z 跑完後僅供離線描述與修復依據。
- **重發前變更**：
  1. 兩台模型上下文同設 131,072，發射前讀回確認；
  2. 冒煙擋門新增兩條：每台至少一份「有填且有被標錯行」的初稿並走完 L 與 R 修復回合；空白初稿比例 `>20%` 不發射。冒煙組不得是 pilot 12 組。
- **分析新增分層**：
  1. 空白初稿單獨一層：「補空白」與「修錯行」分開報；
  2. 截尾事件數按初稿／輪記錄，並按「題組含 `>50 KiB` 頁」×主機分層；
  3. `lock_reverts` 報成違反鎖行比率；L 與 R 差很多時分臂報。
