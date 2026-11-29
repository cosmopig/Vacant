# 本地修復正式批結論檔

> 文件狀態：**決策方 vacant-hope 2026-11-29 核可**。本文只列固定句原文、機械判定、描述表連結與限制；**不作詮釋**。

## 固定句原文

> 在正式批 N=78 組、每組 2 份初稿下，L 對 S 的每組整份全對數差為 +0.36／組（95% 區間 [+0.24, +0.47]，Holm 校正後 p＝0.0002）；在此方法與信心水準下，區間上界為 +0.47／組。符合事前兩條通過規則：Holm 校正後 p<0.05，且點估計至少 +0.2／組；L 有效。

## 機械判定

- `batch_invalid=false`；固定句類別：`pass`。
- 分析程式 sha256：`a50aedce4d700cdf62e0ca8f943137affd1897240fb0a075cae35ef67f1c4dd3`；主評分版本 v2.1，v2 並列。
- 主版本比較分母：L−S 78 組、L−R 78 組；兩個比較剔除組數皆 0，`void_exclusion_high=false`。

| 比較 | 點估計（／組） | 95% bootstrap 區間 | Holm 校正後 p |
|---|---:|---:|---:|
| L−S | 0.358974358974359 | [0.24358974358974358, 0.47435897435897434] | 0.00019998000199980003 |
| L−R | 0.21794871794871795 | [0.11538461538461539, 0.3333333333333333] | 0.00019998000199980003 |

### 判定器分辨力擋門

`gate.passed=true`。三條件的機械數字：

| 條件 | 數字 | 判定 |
|---|---|---|
| 有填錯行數 ≥20 | wrong rows=480 | 通過 |
| 有填錯行被標率 ≥50% | 460/480=0.9583333333333334 | 通過 |
| 錯行被標率 ≥ 正確行被標率的 2 倍 | 正確行被標 20/1982=0.010090817356205853；整數交叉相乘條件 `wrong_flagged*correct_rows >= 2*correct_flagged*wrong_rows` | 通過 |

### E1–E5

| 規則 | 機械輸出 | 觸發／成立狀態 |
|---|---|---|
| E1 | `full_report_success_count_L=119`、`full_report_success_count_S=91` | `triggered=false` |
| E2 | 修復 `B→C=77`、`W→C=367`；損壞 `C→W/D=0`、`B→W=2` | `triggered=false` |
| E3 | 旗標內錯率：D1=1.0、D2=1.0、D3=0.9024390243902439；`row_lock_restore_errors_L=0`、`row_lock_restore_errors_R=0` | `all_classes_below_30pct=false`、`row_lock_restore_fault=false` |
| E4 | `full_report_success_count_L=119`、`full_report_success_count_R=102`；`filled_wrong_repair_count_L=367`、`filled_wrong_repair_count_R=267` | `triggered=false` |
| E5 | 準確腿：F=145、L=119、`holds=true`；成本腿：`evaluable=false`、`upper_at_most_1=null`；`both_legs_hold=false` | 成本腿**不可評估**；原因見限制 |

### 獨立複製自動授權

`independent_replication_authorized=false`。固定句類別是 `pass`，不是「正但未定」；預註冊中「正但未定且點估計 ≥+0.2／組」的自動授權條件未觸發。

## 描述表

第 1 段描述表：

- Markdown：[`ops/redo/audit/repair_formal_20261129/results/DESCRIPTIVE_TABLE.md`](../../ops/redo/audit/repair_formal_20261129/results/DESCRIPTIVE_TABLE.md)，sha256 `0792781dc0bd5f18dfd2526dff31abc92bc9e7ae372c97bbea82e63d0dd548ad`
- JSON：[`ops/redo/audit/repair_formal_20261129/results/descriptive_table.json`](../../ops/redo/audit/repair_formal_20261129/results/descriptive_table.json)，sha256 `d5c64ef025016a950422447baf9ea2111fcfef1fa4a22738143dbaff18951e23`
- 產生腳本：[`ops/redo/audit/repair_formal_20261129/results/build_descriptive_table.py`](../../ops/redo/audit/repair_formal_20261129/results/build_descriptive_table.py)，sha256 `562d47d459f0bf24337d020716ec32419c76559d342ba8942ca4823cdc3b9cb5`

## 限制

1. 教材＝Wikipedia 足球生涯表頁（realrev；窗 2026-07-23～2026-11-20），格式列固定為 `Apps`／`Goals`；本批不支持其他領域或通用產品宣告。
2. 模型＝`qwen/qwen3.5-9b`；ctx＝262144。
3. 執行端＝兩台主機（1003／1004），`llama.cpp cuda12-avx2@2.73.0`；主機只作分層描述。
4. N＝78：2026-11-29T18:00:00Z 截止時通過效度入口且完成 finalize 的組數；N、截止與分母規則依凍結預註冊。
5. 三則凍結後更正（提交 `3d1ecb09c`）：
   - 冒煙擋門 (e) 改為只以「整份空白初稿比例 ≤20%」判定，「任一行空白」只記錄不作擋門。
   - R 臂是「每輪送回行數與 L 相同、保留全部空白行、其餘以確定性分層隨機補足，且保留行鎖」；本實驗沒有撤除行鎖的臂。
   - S（實作目錄名 TB）是「只送回空白行」的 blank-only control，與 L 同回合數上限與同 token 上限；主比較 L−S 是判定器旗標送回可疑行對只送回空白行。
6. 洩漏檢查狀態：初掃 `prompt_leak_check_formal.json` 因 `final/` 已改名為 `final_prov_*`，第 1–7 批清單 sha 解析不到，只掃到第 8 批；補掃 `prompt_leak_check_formal_resolved.json` 依各批 RUN.json 記錄的 manifest sha 解析 16 個 run root，`pass=true`、`rounds=500`、`comparisons=9070`、遮罩後 `hits=0`、`structural_errors=0`。
7. 另由交辦方逐組核對 78 組教材在各清單版本間逐位元相同：每批 RUN.json 的 manifest sha → 對應 `final_prov_*` 目錄 → 每組 `sets/<set>/` 全部檔案 sha256 與清單條目都與 `final/` 相同；結果 78/78。
8. E5 成本腿不可評估：156 個可配對 cells 中 152 個成本可算、4 個成本缺失（原因欄位均為 `no_source_host_fetch_tool_call`），只用 74 組可算組均值；凍結條文規定成本資料不完整時報「不可評」，不得插補，因此 formal_analysis 未輸出成本腿點估計。
9. E5 成本單位限制：`c0_fetch_tokens` 依凍結定義只計 session 中 input＋output、排除 cache；F／L 的 `used_tokens_total` 含 cache，兩者 cache 覆蓋範圍不同。
10. F 用 c0 找到的頁，只回答「頁面找到之後，一開始就給片段是否足夠」；它不是完整做法。
11. 4 格 c0 無抓頁工具呼叫的形狀已列入描述表；該節只記錄行數與工具行為類型，不含候選值、答案、實體名、頁名或路徑。
