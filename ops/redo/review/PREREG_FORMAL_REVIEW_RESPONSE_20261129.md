# 正式批預註冊審查回覆（2026-11-29）

狀態：定稿候選，待凍結。逐條對應 `PREREG_FORMAL_REVIEW_20261129.md` 的 M1–M16。主文：`decisions/prereg/PREREG_20261129_LOCAL_REPAIR_FORMAL_DRAFT.md`。

## M1 — 教材續抓指令與 N=60–80 規則不能機械執行

處理：採納核心問題，並按後續決策方裁決改寫。定稿不再用「跑到 80 才自然產生 manifest」作為凍結機制；第二節固定截止 `2026-11-29T18:00:00Z`，只收截止前已完成且效度通過的組。`formal_materials.py::finalize` 依完成時間排序並輸出 `completion_sequences`、`set_names` 與 `final/manifest.json`；不足 80 但至少 60 時 N_actual 為實際組數，不足 60 不發射。效度失敗、逾時、重名或排除命中的組永久排除、不補、不看內容遞補。`tests/test_formal_materials.py` 覆蓋通過／拒絕／截止 finalize。

## M2 — 正式教材數字組名會讓洩漏檢查與成本程式不通過

處理：採納，選擇推廣檢查器／成本程式而非改教材命名。`prompt_answer_leak_check.py` 的 `SET_RE` 現在同時接受 `set_A01` 與正式批 `set_01`，並有公開測試向量；掃描臂也擴充到 c0、TB/S、L、R、F、FP。`c0_fetch_tokens.py` 的 source-host 正規化可處理數字組名；正式分析程式不是用該檔的 run2c 硬編碼摘要路徑，而是逐格呼叫可重用的 `analyze_c0_dir`。

## M3 — 交叉分配與格內順序不是 runner 現有機制

處理：採納並由決策方改設計，不再假裝現有 runner 支援 rep 層級交叉。正式批改為**每組五臂同台**，因此主機不差異化同一組內的臂；主機只作分層描述。执行改為 wave：完成序號每 10 組一批，批內奇→1003、偶→1004，每批每台一個 root；`make_wave_plans.py` 產生固定 root/plan，批間不評分。`tests/test_wave_plans.py` 鎖住奇偶分台、wave 切分與 byte determinism。格內順序沿用 runner 既有機制，不再聲稱每格獨立 hash。

## M4 — 分母規則自相矛盾，infra/missing 未寫死

處理：採納。定稿第五節以表格寫死：c0 整格 infra void 使 `(組,r)` 從所有臂一起剔除；單臂 infra void 只剔除涉及該臂的比較；非 infra 無報告／部分報告照常評分且缺行算錯；未捕捉 harness 例外或必要完整性欄位缺失 fail-closed 整批。主版本分析單位是兩份初稿在所比較兩臂都非 infra void 的組。兩種敏感度固定為「作廢記 0」與「只用未作廢份改以比例」。剔除數逐比較列出；剔除 `>10%` 主句固定加「作廢比例高」。`tests/test_formal_analysis.py` 覆蓋 c0 void、單臂 void、missing report、harness error 與 10% 邊界。

## M5 — 主檢定沒有可凍結分析程式或完整隨機演算法

處理：採納。已新增 `ops/redo/analysis/formal_analysis.py`（sha256 `a50aedce4d700cdf62e0ca8f943137affd1897240fb0a075cae35ef67f1c4dd3`）。程式固定輸入、root 命名、評分器版本、分母、符號翻轉 10,000 次與種子 `20261130`、bootstrap 2,000 次與種子 `20261129`、Holm 家族、固定句、E1–E5、敏感度與輸出 schema。run2c 只作 `program_path_test_only=true` 的路徑測試，輸出留暫存未提交。

## M6 — 「L 有效」新增 Holm-p 條件未標明是加嚴

處理：採納，並依決策方明文裁決保留加嚴版。定稿第六節明示「先前寫的區間下界 >0 由決策方更正」，且「L 有效」只有兩條：(i) L−S 的 Holm 調整後 p<0.05；(ii) L−S 點估計 ≥+0.2/組。bootstrap 區間照報但不作判定條件。L−R 同法但只作次要解讀。

## M7 — 固定「未定」句會誤寫反向或小型正效果

處理：採納。固定句改為五類：顯著反向、顯著正但未達 +0.2、正但未定、接近零未定、通過。程式逐字內嵌五種句型，區間措辭固定為「在此方法與信心水準下，區間上界為 u」，不再寫「最多相容」。合成測試逐類覆蓋五種句子；「接近零未定」句也明寫這不是效果為零或兩臂一樣的證明。

## M8 — power 數字忽略 Holm 加嚴，且未評估 +0.2

處理：採納；2026-11-29 自審再更正標示。定稿照實寫明原四個數是用 L−S pilot 差分 SD、N=60（下限）的常態近似：+0.3/組為 0.71（未校正）／0.61（決策方所稱「計入 Holm 的最好情況」）；+0.2/組為 0.39／0.29。它們不是 N=80，也不是 L−S／L−R 各別數字。定稿附公式，並列出同一公式求得的 N=60/N=80、L−S/L−R 數字；這些仍是 8 組 pilot 粗算且偏樂觀，不是保證。本批對 +0.2 的檢定力本來不足，「正但未定」是合法結論。v2/v2.1 版本差異也透過主／並列評分器固定，不再混用。

## M9 — v2.1 scorer 實作與封閉規則不符，validity 未跑正式 scorer

處理：採納。`scorer_v2.py` 已修正 E14 邊界：`38, (7)` 只在 v2.1 接受，`38, and (7)` 混合形在 v2/v2.1 都為 `parse_error`；malformed bold（例如 `38** and **(7)`）也為 `parse_error`。`tests/test_scorer_v2.py` 加入這些邊界。`validity.py` 現在 import 並呼叫 `compare_answer_v2(..., scorer_version=...)` 跑 v2.1/v2 synthetic controls，不再用內嵌舊 comparator。程式 sha：`scorer_v2.py` `3b796b3a0515833d275406752355b4e71d5cf59b634f9102c61392fdf46712ce`；規則檔 `0eae94972e77cd5564b9c9cab8f411e95a510785a96e47c730ab2aa1dbaa7f10`。

## M10 — 判定器分辨力門檻與 E3「按類」不能機械計算

處理：採納。定稿第七節寫成資料表式規則：輸入每格 `c0/flags.json`、report 與 scorer verdict；join key `(組,r,claim)`；flag 欄位為 `L/cell.json:c0_flagged_ids`（實際送給 L 的初始旗標）；第一輪 `trigger_flagged_ids` 必須一致，D1/D2/D3 由 c0 report 與紀錄欄位重算；verdict 為 scorer 輸出。分母只含有填行，空白與 parse error 另計。D1=空白／缺失，D2=結構不合格，D3=有填但未被已抓取紀錄支持；重疊照列。E3 的旗標內錯率分母則是該類所有被標行，空白、wrong、wrong_incomplete 與 parse_error 都計為非 correct。門檻聚合層級固定為 pooled 全批，另按主機與類描述；不用任一主機通關或事後選擇。

## M11 — E1/E2/E4 count 與行轉移符號沒有可執行定義

處理：採納。定稿第八節逐字採用附註第七節修訂規則，並補上機械定義：E1 full count 在主版本非作廢 L/S cells 加總；E2 的 C/W/B/D 狀態與 `C→W/D + B→W > B→C + W→C` 寫死；E4 full count 用主版本非作廢 L/R cells，`W→C` 用廣義有填非 correct。row-lock restore error >0 屬 harness 缺陷並整批 fail-closed。分析程式輸出欄位名與這些定義一致。

## M12 — E5 仍有再修訂、單位混用、準確腿不明與程式不可重用

處理：部分採納並由決策方明示第二次修訂。定稿明寫 E5 是第二次修訂，不是附註第一版：準確腿為 F 整份全對數 ≥ L；成本腿為逐格 `(F used_tokens_total + 同格 c0_fetch_tokens) / L used_tokens_total`，先組內平均，再取組層平均比值，bootstrap 95% 上界 ≤1.0。成本資料缺失報「不可評」，不插補。c0 fetch token 的 input/output 排除 cache、F/L used total 含 cache 的限制已在定稿明示；這是凍結定義的一部分，不得事後改成對 F 更不利或更有利。正式分析程式使用泛化的逐格 `analyze_c0_dir`，不用 run2c 硬編碼摘要。2026-11-29 自審補齊 F 的讀法限制：F 用 c0 找到的頁，只回答「頁面找到之後，一開始就給片段是否足夠」，不是完整做法。E5 結論句固定為：「在已有一份找過頁的初稿的前提下，一開始就給片段不比局部修復差、也不比它貴，閉環修復在此任務上不是必要。」

## M13 — token 預算不是硬上限；牆鐘與 cache 計量未寫清

處理：採納並按決策方裁決固定。定稿明寫 B_cap=1,600,000 是**回合邊界截止**，不是 mid-round hard cutoff；輪次啟動前已達 cap 就不再啟動，輪後超過即停止後續輪。最後一輪超支不剔除、不記 0、不當 infra_void；逐格記實際 token 與超支，任一臂平均超支 >10% 報告固定標「預算不等」。牆鐘 `budget_s=1800` 與 `agent_timeout_s=600` 是固定處理條件。`used_tokens_total` 公式固定為 input＋cache creation＋cache read＋output；若紀錄缺 cache 欄位，分析程式只能使用實際落盤的 `used_tokens_total`，不得事後重估。

## M14 — F′ 加入規則不是事前規則

處理：採納並消除分支。附註第九節已補結論；正式批**不加入 F′**，不再保留「加入／只描述／回決策方」的事後選項。F′ 只在附註作外部描述，不進正式臂、不補跑、不影響冒煙或分析。

## M15 — 冒煙擋門不可機械執行，洩漏掃描漏掉 S/TB 與 F′

處理：採納。定稿第十節逐項寫死 (a)–(h) 的輸入、欄位與通過條件，並指定 `sandbox_negctl.py --formal-shape` 與 `netns_selftest.py` 作為 negative/selftest 入口。(d) 定義「真的走完」所需 artifact；2026-11-29 自審補齊決策方核可的機械放行條款：一台 4 組冒煙都沒有「有填且被標的錯行」、其餘 (a)(b)(c)(e)(f)(g)(h) 全過、另一台已過 (d)、且 `repair_path_sha.json` 記錄 `repair_path_unchanged: true` 時才放行；這是機械條件，不是人工放行。repo 目前沒有正式批 (a)–(h) 冒煙擋門的機械檢查程式；補上之前由交辦方依同一機械條件判定。洩漏檢查已擴充到 c0/S(TB)/L/R/F/FP 與數字組名；結構異常或遮罩後命中皆非零即不通過。row-lock restore error >0 整批作廢。

## M16 — 排除清單與教材效度檢查可重現性不足

處理：採納。排除摘要已封存為 `ops/redo/audit/repair_formal_20261129/exclusion_summary.json`（sha256 `47b107bb05698506b471d9fdb8d4fb3241ecc56a89a76f737f795821e40b33f9`），內含 14 個 source key、每個 manifest sha256、sets/titles counts、總數 411；排除清單本身 sha256 `d875d9b9cefbc2e40ac161ddbebec9de261cee0500620b30d88cc43b74f73429`。`realrev_formal_exclusions.py` 支援 required manifests，缺一不可靜默漏收。效度入口固定為 `formal_materials.py::process_set`／`finalize`，並引用 `audit_validity.py` sha256 `9acb1b8fe12c32745445762dce7e1a323d0ee150066bdf81136d0ea6365c6ca5`、`validity.py` sha256 `d34efd493f32db30f44d987ee4d71e96489ff4565e0126be18461ed03bd97632`；任一效度項失敗即整組排除。

## 自審修正（2026-11-29）

交辦方自審後，定稿候選另作 4 處修正；本節與主文修正處優先於前文對應摘要：

1. 第五節整份全對定義改為「該組該 r 的報告中全部必填 claim（模板全部行）皆為 correct」。`formal_analysis.py` 第 292 行原實作 `correct == lines_total` 正確，未改程式；sha256 維持 `a50aedce4d700cdf62e0ca8f943137affd1897240fb0a075cae35ef67f1c4dd3`。
2. 第六節檢定力數字更正：原四個數是以 N=60（下限）與 L−S pilot SD 作的常態近似；0.71／0.39 為未校正，0.61／0.29 為決策方所稱「計入 Holm 的最好情況」，不是 L−S／L−R。主文附算式，以及用 `ops/redo/audit/repair_pilot_run2c_20261129/sample_size.json` 的 SD 與同一公式算出的 N=80 數字。
3. F 臂讀法與 E5 結論句補齊：F 用 c0 找到的頁，回答的是「頁面找到之後，一開始就給片段是否足夠」，不是完整做法；兩腿都成立時逐字輸出「在已有一份找過頁的初稿的前提下，一開始就給片段不比局部修復差、也不比它貴，閉環修復在此任務上不是必要。」
4. 第十節冒煙擋門 (d) 補上決策方核可的機械放行條款：一台 4 組冒煙都沒有「有填且被標的錯行」、其餘 (a)(b)(c)(e)(f)(g)(h) 全過、另一台已過 (d)，且 `repair_path_sha.json` 記錄 `repair_path_unchanged: true` 才放行；有任一相關函式不同即不適用。repo 尚無正式批 (a)–(h) 冒煙擋門的機械檢查程式，補上前由交辦方依此機械條件判定。

## 凍結前聲明

以上處理已反映於定稿候選、分析程式或測試。凍結時仍須記錄預註冊文件自身 sha256 與凍結提交；未凍結前不得發射正式批。
