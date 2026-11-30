# 第二模型批 vs 複製批：計畫與驅動相容性對照表

日期：2026-11-30。範圍：只比對機械設定與驅動控制流；不含任何私有絕對路徑、內網位址、答案值或題目內容。`${D2_PRIVATE}` 只作占位符。主機以 `1003`／`1004` 標籤表示。

判定口徑：

- **相同**：兩批逐位元或逐欄位相同，且必須相同。
- **預期差異**：交辦與預註冊明列應不同的項目。
- **已說明的其他差異**：不是交辦列舉的預期項目，但為實作預期差異所必需，或只改私有執行檔名／證據保存位置；逐項列在後半表。
- **不相容**：會改變實驗處理、分母、評分、分配、盲性或 fail-closed 規則且沒有事前依據。本表目前無此類項目。

## 一、必須相同的實驗承重設定

| 欄位 | 複製批 | 第二模型批 | 判定 | 依據 |
|---|---|---|---|---|
| 五臂 | A/S(TB)/L/R/F | A/S(TB)/L/R/F | 相同 | 預註冊逐字沿用；外包裝不改臂集合 |
| 每組初稿 | r1/r2 兩份共用初稿 | r1/r2 兩份共用初稿 | 相同 | `reps=2` 不變 |
| wave 大小 | 10 個完成序號 | 10 個完成序號 | 相同 | 凍結 `make_wave_plans.py` 的 `WAVE_SIZE` 不變 |
| 分台規則 | 完成序號奇數到 1003、偶數到 1004 | 同左 | 相同 | 凍結產生器不變；不看內容分配 |
| root basename | `repairformal_wKK_q9_HOST` | 同左 | 相同 | 凍結分析程式只接受此形狀；`q9` 在第二模型批只是名稱相容，不是模型宣告 |
| B_cap | 1,600,000 cache-inclusive tokens | 同左 | 相同 | 外包裝照樣傳 `--b-cap 1600000` |
| 回合／時間 | 最多 2 回合；`budget_s=1800`；`agent_timeout_s=600` | 同左 | 相同 | runner 與計畫模板未改 |
| runner | `ops/d2/run_expT.py` | 同一支、同一 sha256 | 相同 | 不修改 runner |
| feedback | `ops/d2/expT_feedback.py` | 同一支、同一 sha256 | 相同 | 不修改修復回饋邏輯 |
| 評分器 | v2.1 主版本、v2 敏感度 | 同左 | 相同 | 分析程式與 scorer 都是同一凍結 sha256 |
| 正式分析程式 | `formal_analysis.py` sha256 `a50aedce…` | 同左 | 相同 | 全批完成後才執行一次 |
| prompt 洩漏檢查 | frozen 版留存、resolve 版為 authoritative | 同左 | 相同 | 兩支程式與使用順序不變 |
| 行鎖／完整性欄位 | L/R row-lock、F snippets 計數缺失即 fail-closed | 同左 | 相同 | 驅動判定沿用同一機械欄位 |
| 盲性 | 分析完成前不看正確性、不逐 wave 評分 | 同左 | 相同 | 第二模型逾時擋門只讀 timeout flag／wall clock |

## 二、交辦／預註冊明列的預期差異

| 欄位 | 複製批 | 第二模型批 | 判定 | 相容性說明 |
|---|---|---|---|---|
| 模型 | `qwen/qwen3.5-9b` | 第一順位 `google/gemma-4-e4b`（量化 `@q4_k_m`）；備援 `meta-llama-3.1-8b-instruct` | 預期差異 | 這是本批唯一實驗處理變動；整批只使用冒煙選定的一個順位 |
| context | 262144 | 要求 131072；freeze 記兩台 parallel-2 實際讀回且一致的值 | 預期差異 | 模型能力限制；parallel 仍固定 2 |
| GGUF 檔稽核 | 不記 GGUF size/sha | 記 size/sha；primary 兩台 sha 必須一致，backup 必須等於預註冊 HF LFS sha256 | 預期差異 | 防止兩台同名不同檔；GGUF sha 由遠端 PowerShell `Get-FileHash` 讀回 |
| agentcfg（pi `models.json`） | qwen provider key `lmsHOSTq9`、ctx 262144 | 依 slot 產生 `lmsHOSTe4b` 或 `lmsHOSTl31`、模型 id/name/ctx 改為所選模型 | 預期差異 | provider endpoint、maxTokens 與 `reasoning_effort: none` 不變；兩批由凍結 generator 產生的 wave plan 都不帶 template 的 `install_json`，只換模型配置 |
| 教材來源 | 新抓取、處理到截止，finalize 後 N=80 | 重用複製批封存 80 組，manifest sha256 `8f24bcf9915a5cc353c022df96b814f701ae2c8b499830a9c8b125a0b8dd80be` | 預期差異 | 題目相同使跨模型描述可比；初稿仍全部由第二模型重新產生 |
| N 決定 | 截止時 80，或 60–79 可發射、少於 60 停止 | 固定 N=80，無截止、無補位 | 預期差異 | 因教材已封存；預註冊明寫 |
| 排除清單 | 驅動重建 651 union，finalize 前再跑獨立檢查 | 重用複製批 651 檢查結果與排除摘要 sha256 `d55b475658128c70780fa868d6fd456b32ac830b2ceb3b4ed255e1d48413ad07` | 預期差異 | 本批不抓新教材，因此沒有新標題可再排除；不重用 9B 任何輸出格 |
| root 父目錄 | `${D2_PRIVATE}/repairrepl_roots_20261130/` | `${D2_PRIVATE}/repair2m_roots_20261130/` | 預期差異 | 批次隔離；root basename 不變 |
| 計畫目錄 | `ops/d2/plans/replication/` | `ops/d2/plans/second_model/` | 預期差異 | 預註冊指定輸出位置 |
| audit 目錄 | `ops/redo/audit/repair_replication_20261130/` | `ops/redo/audit/repair_second_model_20261130/` | 預期差異 | 預註冊指定輸出位置 |
| 冒煙根目錄 | `${D2_PRIVATE}/repairrepl_smoke_20261130/` | `${D2_PRIVATE}/repair2m_smoke_20261130/` | 預期差異 | 預註冊指定輸出位置 |
| 冒煙 (b) | sandbox negative control 作為 (b) | 以正式格實際組態做可見範圍檢查；run dir 形狀為 `${D2_PRIVATE}/repair2m_roots_20261130/<root>/cells/<set>/<rep>/<arm>/round_1/run` | 預期差異 | 新私有 `repair2m_vischk.sh`；只輸出層數與計數，不輸出名稱 |
| 冒煙逾時規則 | 無此硬門檻 | (i) 兩台冒煙格合計，任一 agent run `rc=="timeout"` 或 wall clock 達 600 秒即該格逾時；比例 >35% 則該模型不發射 | 預期差異 | `smoke_timeout_audit.py` 只使用 timeout/rc 與 `wall_s` 欄位，不輸出也不判讀正確性 |
| 模型順位 | 無備援；qwen 冒煙不過即停止 | primary 冒煙不過才換 pre-registered backup；backup 也不過則停止回決策方 | 預期差異 | 順位在冒煙前寫死，不看冒煙內容挑模型 |

## 三、其他差異（全部列出；均不改變實驗處理或評分）

| 欄位 | 複製批 | 第二模型批 | 判定 | 說明 |
|---|---|---|---|---|
| wave 計畫產生 | 直接呼叫凍結 `make_wave_plans.py` | 同一凍結產生器產生後，由 `make_wave_plans_second_model.py` 外包裝只改 model/provider/agentcfg metadata | 已說明的其他差異 | 這是實作「只換模型」的最小外包裝；凍結產生器檔案不改，wave split、root 名、B_cap、scoring 仍由凍結程式決定 |
| freeze builder | replication 版固定 qwen 四欄 readback | 第二模型版 `build_freeze.py` 另存，slot-aware，驗 primary/backup、ctx、parallel、engine、GGUF size/sha | 已說明的其他差異 | 模型順位與 GGUF 稽核的必要後果；replication 版未改 |
| freeze 時點 | 模型讀回後、冒煙前建立 freeze | 冒煙決定 slot 後才建立 freeze | 已說明的其他差異 | 第二模型有 primary/backup 順位；若在冒煙前 freeze primary，backup 冒煙合法化會自相矛盾。凍結仍早於正式 wave |
| 冒煙輸出配置 | 單一 smoke 目錄 | smoke 根目錄下分 `primary/`、`backup/` | 已說明的其他差異 | 保留順位證據、避免 backup 覆寫 primary；仍全部位於預註冊 smoke 根目錄內 |
| 冒煙輸入產生器 | formal builder 輸出後直接判定 | 同一 formal builder 產生基礎欄位，再由驅動覆寫/加入第二模型 metadata、`b_visibility_realcfg`、`i_agent_timeout` | 已說明的其他差異 | 不重寫歷史 formal builder；新增欄位是預註冊新 (b)/(i) 的機械輸入 |
| sandbox negative control | gate (b) 的一部分 | 仍執行但降為補充證據，不作 (b) 判定 | 已說明的其他差異 | 新 (b) 已由實組態可見範圍檢查取代；保留補充檢查不放宽硬門檻 |
| 驅動 state/log/NOTICE/wave log/unit 名 | `repairrepl_*` | `repair2m_*` | 已說明的其他差異 | 交辦明令不准與複製批共用；避免跨批續跑狀態混淆 |
| smoke live 父目錄 | `/tmp/vacant_repl_fslive` | `/tmp/vacant_repair2m_fslive` | 已說明的其他差異 | 只隔離臨時 live 目錄；不改 sandbox 掛載形狀或權限 |
| 驅動工作樹 | replication 驅動預設指向 replication worktree | 第二模型驅動預設指向本批 worktree | 已說明的其他差異 | 兩批程式分開凍結；不影響受測 runner 的 sha |
| 相容性報告形式 | driver dry-run 產生 timestamped compat JSON/MD audit 檔 | 本表為人工核對的固定對照表；driver `--dry-run` 另輸出靜態相容列，不寫 state、不連遠端 | 已說明的其他差異 | 本批尚未凍結；dry-run 不得製造假發射證據。freeze 時本表納入 freeze files |
| GGUF hash 傳輸 | replication 無此步驟 | 本地 emitter 產生 PowerShell payload，scp 到遠端命名 `hash_model.ps1`，再以指定 PowerShell 命令執行 | 已說明的其他差異 | GGUF 稽核的實作細節；只讀遠端模型檔 hash，不改遠端模型狀態 |
| 模型 API 健康檢查 | 固定檢查 qwen id + ctx 262144 | 從所選 slot 的 readback JSON 取實際 model id/ctx 再檢查 | 已說明的其他差異 | 與「實際 ctx 以讀回為準」一致 |

## 四、逐項否定檢查

以下項目**沒有**差異，且第二模型驅動不得引入差異：

1. 不修改 `ops/redo/repair_materials/make_wave_plans.py`、`ops/d2/run_expT.py`、`ops/d2/expT_feedback.py`、`formal_analysis.py`、scorer 或 prompt 洩漏檢查程式。
2. 不重用、不重跑、不引用 9B 正式批或複製批的任何輸出格；重用的只有教材與排除檢查結果。
3. 不改變 wave 分台、組內同台、r1/r2 配對、臂順序限制、B_cap、回合上限、行鎖、評分器或主/次比較。
4. 不在冒煙或 wave 間查看正確性；逾時比例只使用 timeout/rc 與 wall-clock 欄位。
5. 不把 root basename 中的 `q9` 解讀為第二模型批使用 qwen；它只是凍結分析程式要求的相容名稱。
6. 不以 backup 的事後表現挑順位；只有 primary 冒煙硬門檻未過時才進 backup，backup 也未過則停止。

## 五、殘餘操作風險（不是設計差異）

1. GGUF 檔名由遠端 `lms ls --json` 的 path 推出；若 LM Studio JSON schema 改變，readback fail-closed，不猜路徑。
2. 1004 的遠端輸出仍照複製批驅動以 big5 解碼；hash 本身為 ASCII，不受編碼影響。
3. `--dry-run` 只驗本機靜態檔、私有教材 sha、腳本存在與 Python 語法；不驗遠端模型、不驗 LM Studio schema、不載入模型。
4. 本表只證明設定相容，不證明第二模型會通過冒煙或主檢定。

## 六、總判定

在已檢查的計畫與驅動設定中，除交辦預期的模型、agentcfg、教材重用、root 父目錄、冒煙 (b) 與逾時規則外，其他差異已全部列於第三節；這些差異是順位備援、GGUF 稽核、證據隔離或私有檔名隔離的實作後果，不改變實驗處理、分母、分配、評分或盲性。目前未發現未說明的不相容差異。
