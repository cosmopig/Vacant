# 證據導向局部修復：文獻查證與定位分析（2026-11-30）

- 文件性質：只寫文件；不呼叫模型、不重跑實驗、不改任何凍結檔。查閱日期一律 2026-11-30。
- 機器可讀版：`docs/research/lit_evidence_guided_repair_verified.json`（同內容的查證表與方法卡欄位）。
- 我們自己的結果只引用下列檔案，數字照抄、不重算：
  - `decisions/conclusions/CONCLUSION_20261129_LOCAL_REPAIR_FORMAL.md`（固定句、擋門、E1–E5）
  - `decisions/prereg/PREREG_20261129_LOCAL_REPAIR_FORMAL_DRAFT.md`（臂定義；含三則凍結後更正）
  - `ops/redo/audit/repair_formal_20261129/results/DESCRIPTIVE_TABLE.md`、`TOKEN_SL_DESCRIPTION.md`
  - `ops/redo/audit/repair_formal_20261129/posthoc_deterministic_extract/POSTHOC_DETERMINISTIC_EXTRACT.md`、`RULES_v1.md`

## 0. 閱讀方式與限度（先講清楚）

1. 每篇都從正式出處下載 PDF（ACL Anthology、proceedings.iclr.cc、proceedings.neurips.cc、arXiv），轉成純文字後閱讀**摘要、引言、方法節、實驗設定節**，其餘（附錄、表格）以關鍵字定位到段落再讀該段。**沒有逐頁通讀全文**；下表「讀了哪幾節」照實列。
2. PDF 轉文字會把表格攪亂；表格數字只採用在正文或摘要中以句子寫出的，表格內數字不引用。
3. OpenReview 的條目 API 在查閱當天回「Challenge verification required」，只有搜尋 API 回得了標題與 venue 欄位；凡是只靠 OpenReview 搜尋結果得知的 venue，標「OpenReview 搜尋列出，條目頁未開啟」。dblp 與 Semantic Scholar 當天分別回機器人驗證頁與 429，沒用上。
4. 交辦清單本身**只有標題、會議名與 Anthology ID，沒有任何效果數字**；所以「流傳的數字逐一對原文」能對的只有出處欄位。各篇摘要裡的數字是我從原文抄的，不是清單上的。

## 1. 查證表

| # | 清單寫法 | 查到？ | 正式出處（查閱 2026-11-30） | 作者單位（取自 PDF 首頁） | 讀了哪幾節 | 清單欄位對原文 |
|---|---|---|---|---|---|---|
| 1 | RARR（ACL 2023） | 是 | ACL 2023 長文，`2023.acl-long.910`，pp. 16477–16508，doi:10.18653/v1/2023.acl-long.910；https://aclanthology.org/2023.acl-long.910/ ；arXiv:2210.08726v3 | 作者：Gao, Dai, Pasupat, Chen, Chaganty, Fan, Zhao, Lao, Lee, Juan, Guu；單位行未從 PDF 核 | 摘要、§1–§5、Limitations 中「3 random runs」段 | 會議、年份：相符 |
| 2 | RAC（Findings of EMNLP 2025，2025.findings-emnlp.1370） | 是 | Findings of EMNLP 2025，`2025.findings-emnlp.1370`，pp. 25145–25159，doi:10.18653/v1/2025.findings-emnlp.1370；https://aclanthology.org/2025.findings-emnlp.1370/ ；預印本 arXiv:2410.15667v1 | UC Santa Cruz（Changmao Li, Jeffrey Flanigan） | 摘要、§1、方法、實驗設定、呼叫次數比較表的說明文字 | 標題、會議、ID：相符 |
| 3 | CRITIC（ICLR 2024） | 是 | ICLR 2024 poster（OpenReview `Sx038qxjek`）；proceedings.iclr.cc 2024，pp. 57734–57811；arXiv:2305.11738v4 | 作者：Gou, Shao, Gong, Shen, Yang, Duan, Chen；單位行未從 PDF 核 | 摘要、§1、§3 方法、§4 各任務設定、附錄 D.3（工具成本）標題段 | 會議、年份：相符 |
| 4 | REFLECT: Intervention-Supported Error Attribution for Silent Failures in LLM Agent Traces | 是 | arXiv:2606.09071v1（2026-06-08）；PDF 頁腳自述「Accepted at the ICML 2026 Workshop on Failure Modes in Agentic AI (FAGEN)」——**工作坊官網未查，接受與否只是論文自述** | UCLA、Cisco、University of Mississippi | 摘要、§1–§3、§4.1 設定、附錄 K（計算成本）與 placebo 段 | 標題：相符；清單未寫出處 |
| 5 | HarnessFix: From Failed Trajectories to Reliable LLM Agents | 是，但標題不同 | arXiv:2606.06324v2（v1 2026-06-04，v2 2026-07-02，cs.SE），原標題「From Failed Trajectories to Reliable LLM Agents: Diagnosing and Repairing Harness Flaws」；HARNESSFIX 是文中方法名，不在標題 | 中國科學院軟體研究所、中國科學院大學、天津大學 | 摘要、§I、§IV 實驗設計（RQ、基準、模型）、§III-C Scoped Repair 標題段 | 標題：**不符**（清單把方法名當標題前綴、少了副標） |
| 6 | ProvenanceGuard: Source-Aware Factuality Verification for MCP-Based LLM Agents | 是 | arXiv:2606.18037v3（v1 2026-06-16，v3 2026-08-27，cs.AI）；未見會議出處 | Multiverse Computing 等 | 摘要、§I、§II 相關研究、修復迴圈段、延遲與成本段 | 標題：相符 |
| 7 | VeriTrail: Closed-Domain Hallucination Detection with Traceability | 是 | arXiv:2505.21786v2（v2 2026-02-28）；ICLR 2026 Poster（OpenReview 搜尋列出，條目頁未開啟） | Microsoft Research（Metropolitansky, Larson） | 摘要、§2–§4、附錄 D（計算成本）標題段 | 標題：相符；清單未寫出處 |
| 8 | TRACER: Verifiable Generative Provenance for Multimodal Tool-Using Agents | 是 | arXiv:2605.09934v1（2026-05-11，cs.CL） | 中國科學院瀋陽計算技術研究所、中國科學院大學、中國科學院自動化所、齊魯工業大學 | 摘要、§1、§3 方法標題段、§5.1 主結果段、附錄 B 實驗細節段 | 標題：相符 |
| 9 | From Agent Traces to Trust（綜述） | 是 | arXiv:2606.04990v6（v6 2026-10-15，cs.CR），全題「From Agent Traces to Trust: A Survey of Evidence Tracing and Execution Provenance in LLM Agents」 | University of Southern Queensland 等 11 個單位 | 摘要、分類架構圖說明、以「repair」關鍵字定位的段落 | 標題：相符（清單只寫前半） |
| 10 | FAVA | 是 | arXiv:2401.06855v4（2024-08-12 版）；COLM（OpenReview 搜尋列出 venue「COLM」，條目頁未開啟，年份未從正式頁核到） | University of Washington、CMU、Allen Institute for AI | 摘要、§1、資料生成與訓練段、成本註腳 | 清單未寫出處 |
| 11 | 「錯誤定位交給 AI、事實替換交給確定性程式」的 2026 預印本 | **沒找到完全吻合的**；最接近的是 AtomCite | AtomCite：arXiv:2609.05802v1（2026-09），「Verification and Correction of Supplied Page-Level Citations in Multi-Page Documents」；它換的是**引用頁碼**，不是事實值 | 作者單位：PDF 轉文字未取出單位行，**查不到** | 摘要、§1 貢獻、§5 實驗設定、圖 1 修復政策說明 | 見 §1.1 |
| 補 | EVER | 是（僅預印本） | arXiv:2311.09114v2；OpenReview 搜尋另列一筆 ACL ARR 2024 June 投稿（標題改為「…Generation-Time Verification and Rectification」）；**正式出版處查不到** | （首頁單位行未核） | 摘要、§1、基準與比較段 | — |
| 補 | Chain-of-Verification（CoVe） | 是 | Findings of ACL 2024，`2024.findings-acl.212`，pp. 3563–3578；arXiv:2309.11495 | 作者：Dhuliawala, Komeili, Xu, Raileanu, Li, Celikyilmaz, Weston；單位行未核 | 摘要、§3 方法、§4 任務、§7 成本段 | — |
| 補 | FActScore | 是 | EMNLP 2023 主會，`2023.emnlp-main.741`，pp. 12076–12100；arXiv:2305.14251 | 作者：Min, Krishna, Lyu, Lewis, Yih, Koh, Iyyer, Zettlemoyer, Hajishirzi；單位行未核 | 摘要、§3 估計器 | — |
| 補 | SAFE（Long-form factuality in large language models） | 是 | NeurIPS 2024，Vol. 37，pp. 80756–80827，doi:10.52202/079017-2567；arXiv:2403.18802v4 | 作者：Wei, Yang, Song, Lu, Hu, Huang, Tran, Peng, Liu, Huang, Du, Le；單位行未核 | 摘要、§3 SAFE、成本段 | — |
| 補 | 確定性 attribution 檢查代表作 | 是 | QUIP-Score（Weller 等，「"According to ..." Prompting Language Models Improves Quoting from Pre-Training Data」，arXiv:2305.13252v2；**會議出處未核**）；CAMS（「Attributable by Construction」，arXiv:2606.23989v5） | QUIP：Johns Hopkins University；CAMS：單位未核 | QUIP：摘要、§2 指標；CAMS：只讀摘要 | — |

### 1.1 第 11 項的查找過程與結論

- 在 arXiv API 用十餘組組合查（`deterministic` × `hallucination`／`factual`／`correction`／`repair`／`replace`／`substitut*`／`localiz*`，以及標題含 `deterministic` 者）；也在已下載的 REFLECT、HarnessFix、ProvenanceGuard、TRACER、VeriTrail、綜述全文裡找「deterministic replace/substitute/patch/edit/correct」與「LLM localiz… deterministic」句型，**六篇都零筆**。
- 最接近的是 **AtomCite**：LLM 子 agent 逐條核對「主張 × 被引頁面影像」，判定後交給**有型別的確定性修復政策**（KEEP／REMOVE／FIX-PAGE／KEEP+FLAG）。分工形狀對得上，但被替換的是**頁碼引用**而不是答案值。
- 另兩篇部分相近：ProvenanceGuard 的修復迴圈「many blocked full-trace cases terminate through deterministic evidence-only rewrites, blocked-claim pruning, or fallback text」；CAMS 的出處由逐字引文**確定性**解析到 token span，但那是生成時的構造，不是事後替換。
- 結論：**查無與描述完全吻合的那一篇**；不能確認交辦方指的是 AtomCite。若交辦方能給標題或編號，再補查。

### 1.2 原文摘要裡的數字（我抄的，供日後引用前再核）

| 篇 | 原文句子中的數字 | 對原文 |
|---|---|---|
| RAC | 「up to 30% improvements over the LLM baselines」 | 相符（Findings 版摘要） |
| RARR | 3 次重跑標準差 Attr_auto 1.2、Pres_Lev 0.5、F1AP 1.0；「answer accuracy drops modestly … (up to 2.6%)」 | 相符 |
| REFLECT | 正確修復提示比無提示 +42.0pp、比 placebo 提示 +32.0pp（修正準確率） | 相符 |
| HarnessFix | 相對初始 harness 提升 6.3%–18.4%（任務完成率），三次獨立執行平均 | 相符 |
| ProvenanceGuard | held-out 40 條 trace／361 條主張：reject/block F1 0.802、來源準確率 0.858（260 條可判來源）；MiniCheck 0.783、RAGAS 0.758、AlignScore 0.662、SummaC-ZS 0.436；多來源基準 F1 0.846、source+relation 0.229；173 個被擋答案全部收斂，其中 144 個要用 fallback | 相符（v3 摘要） |
| TRACER | Qwen3-VL-8B-Instruct：答案準確率 78.23%、摘要準確率 95.72%，比最強閉源工具基線高 23.80pp；測試集工具呼叫 4,949 → 3,486 | 相符 |
| AtomCite | 二元驗證準確率約 93%；引用精確率 34% → 87–90%，保留 90% 以上正確主張；DocCite 928 注入＋2,468 候選自然錯誤，人工確認 1,909 | 相符 |
| SAFE | 與群眾標註一致 72%（約 16k 事實）；100 個不一致案例中 SAFE 對 76%；「more than 20 times cheaper」；496 份回應共 $96.31（$0.19／份），對照 FActScore 人工 $4／份 | 相符 |
| FAVA | 訓練資料生成 API 費用「already $3k」（註腳） | 相符 |
| CAMS | 多來源歸屬準確率 38% → 64% | 相符（只讀摘要） |

## 2. 方法卡

欄位：驗證訊號來源／判定由誰做／修改範圍／任務與指標／模型／成本怎麼報／有沒有「同數隨機」或「只補空白」這類對照。

**我們（正式批，作對照用）**
- 訊號：agent 自己在 c0 抓過的頁（頁池），判定器 D1 空白、D2 格式不合、D3 有填但值在已抓頁中找不到（`PREREG_…FORMAL_DRAFT.md` §七第 4 點）。
- 判定：確定性程式，不看答案、不用模型。重寫：同一個 agent 模型（`qwen/qwen3.5-9b`）。
- 範圍：只准改被標行，未標行由程式還原（行鎖）；最多 2 回合。
- 任務／指標：Wikipedia 足球生涯表 `Apps`／`Goals` 填表；每組整份全對份數差。
- 成本：每格 `used_tokens_total`（含 cache），逐臂均值；E5 成本腿因 4 格缺 c0 抓頁 token 判「不可評估」。
- 對照：S＝只送回空白行（blank-only）；R＝同數、保留空白行、其餘確定性分層隨機補足；A＝只有初稿；F＝一開始就給片段。

**RARR**：訊號＝自己產生查詢後用 Google 搜尋取回的網頁片段；判定＝少樣本提示的 PaLM 540B 做 agreement 判定與編輯；範圍＝逐句編輯並以「保留度」（Pres_Lev，Levenshtein）量化改了多少；任務＝NQ／SQA／QReCC 的長答案，指標 Attr_auto、Pres、F1AP 與人工評；成本未以 token 報；對照為 EFEC、LaMDA 式基線，**沒有隨機改句或只補空白對照**。
**RAC**：訊號＝與 RAG 同一批檢索文件；判定＝LLM 把輸出拆成原子事實並逐條驗證（含「文件未提及」NM 類），再修正、重寫；範圍＝錯的原子事實；任務＝TruthfulQA（BLEURT／ROUGE 等）、人物傳記（FActScore）；模型＝GPT-3.5-Turbo、GPT-4o、Llama 2-7B-Chat、Llama3-8B-Instruct、Mistral-7B-Instruct；成本以「生成呼叫次數／檢索次數」的表與 RARR、CRITIC、EVER 對比，**沒報 token**；對照沒有隨機或只補空白。
**CRITIC**：訊號＝外部工具（搜尋、程式直譯器、毒性分類 API）；判定＝同一個 LLM 讀工具輸出後自評並改；範圍＝整個答案重寫；任務＝AmbigNQ／TriviaQA／HotpotQA（各隨機抽 500 驗證題，EM／F1）、數學程式合成、去毒；模型＝text-davinci-003、gpt-3.5-turbo、LLaMA-2 7B/13B/70B；成本在附錄 D.3 討論工具使用成本；對照含「不用工具的自我修正」，沒有隨機挑錯。
**REFLECT**：訊號＝針對候選錯步注入修正後重放，看最終答案是否由錯翻對；答案正確與否以**確定性**檢查（WTQ、GAIA 字串比對；SWE-bench 測試套件）；判定＝gpt-5.2-2025-12-11 當稽核者與 agent（另跑 Claude Opus 4.6 當稽核者）；範圍＝定位一步並從該步重放，不改前綴；任務＝WTQ、GAIA、SWE-bench（TRAIL 的 trace 與人工標註）、BBM；指標＝定位 EM／Off-1；成本＝附錄 K 逐方法每條 trace 的實測 token（例如 AgentRx 每條 20,023–157,599 token）；對照＝**placebo 提示**與無提示（正文 +32.0pp／+42.0pp），沒有同數隨機挑步。主設定給定預期答案（oracle），另有不給答案的 proxy 設定。
**HarnessFix**：訊號＝失敗軌跡編成 HTIR（步驟資料流／控制流＋對應 harness 檔）；判定＝LLM 歸因到步驟與 harness 檔，彙整成 flaw record；範圍＝**改 harness 檔**（提示模板、工具規格、設定），以修復運算子限定範圍，迴歸測試驗收；任務＝GAIA、SWE-Bench Verified、AppWorld、Terminal-Bench 2.0 Verified，任務完成率；模型＝GPT-5 mini，轉移到 Qwen3.5 Plus、DeepSeek V3.2、Gemini 3 Pro、Claude Sonnet 4.5；成本＝Tokens（百萬）；對照＝人工設計 harness 與自我演化基線，沒有隨機改檔對照。
**ProvenanceGuard**：訊號＝已擷取的 MCP trace（穩定工具 ID、來源 ID、原始工具輸出）——**也是 agent 已取得的內容**；判定＝規則式拆主張＋路由器＋NLI＋注意力 token 對齊代理分數＋隨機森林校準；範圍＝放行／擋下，擋下時走 RARR 式修復，很多案例以確定性的「只留證據」改寫、刪主張或 fallback 文字收尾；任務＝281 條真實醫療 MCP trace；指標 reject F1、來源準確率；成本＝延遲（離線閘門），沒看到 token；對照＝MiniCheck、RAGAS、AlignScore、SummaC-ZS，以及 50 例人為來源互換探針；沒有隨機或只補空白對照。
**VeriTrail**：訊號＝多步生成過程的中間產物（DAG）與原始文件；判定＝LLM 拆子主張、選證據、下判決，沿生成圖往回追；範圍＝偵測與追溯，不修改；任務＝FABLES+、DiverseSumm+，macro F1、平衡準確率；模型＝gpt-4o-2024-08-06 為主，另跑 DeepSeek-V3、gemini-2.5-flash、mistral-large；成本＝附錄 D 每條主張美元；對照＝AlignScore、MiniCheck、RAG、長上下文，沒有隨機對照。
**TRACER**：訊號＝每條主張對應的工具觀察（訓練時的 provenance 獎勵）；判定＝訓練後的模型自己輸出出處，RL 獎勵懲罰捏造出處；範圍＝生成時，不是事後修；任務＝自建 TRACE-BENCH（多模態多工具）；模型＝Qwen3-VL-8B-Instruct SFT＋RL；成本＝以工具呼叫次數報；對照＝閉源模型加工具、只用工具的 SFT。
**From Agent Traces to Trust（綜述）**：整理證據歸屬、工具安全、記憶、執行出處；在我讀到的範圍內是分類與文獻整理，沒有新實驗。以「VeriTrail」「ProvenanceGuard」「RARR」字串搜尋全文都是 0 筆。
**FAVA**：訊號＝Contriever 從 2023-01 英文維基檢索；判定與修改＝同一個以合成資料微調、以 Llama2-7B 為底的模型逐 span 標錯並編輯；任務＝細粒度幻覺偵測與編輯，編輯後以 FActScore 評；對照＝檢索增強的 ChatGPT／GPT-4、FActScore；成本只見訓練資料 $3k 註腳。
**EVER**：生成時逐句驗證與修正（不等全文寫完）；檢索用 Serper Google；任務＝傳記（FActScore）、多跳推理；對照＝RARR、CoVe 等。
**CoVe**：訊號＝模型自己（不檢索）；判定＝模型先規劃驗證問題、分開作答（factored）再改；範圍＝整個回應；任務＝Wikidata 清單、Wiki-Category、MultiSpanQA、長篇傳記；模型＝Llama 65B；成本只以文字說明多生成的 token。
**FActScore／SAFE**：評估器不修改。FActScore 把傳記拆原子事實、對維基檢索驗證；SAFE 用 gpt-3.5-turbo-0125 加 Serper 搜尋逐事實判定，成本以美元報（$0.19／回應）。
**AtomCite**：訊號＝被引頁的影像（與 OCR 文字對照）；判定＝LLM 子 agent；修改＝**確定性**有型別政策；主要標註也是確定性的（被引頁是否屬於金標頁集合）；模型＝gemini-3.1-pro-preview、claude-opus-4-8、gpt-5.6-sol；成本＝每條件每例呼叫數、token、牌價成本都記錄；對照＝**compute-matched 控制組**（預算 3.4 倍 OCR 牌價成本、每例 3.5 次呼叫）。
**QUIP-Score**：用 Bloom filter 存語料 n-gram，算輸出中有多少 n-gram 逐字出現在語料——**判定完全不用模型**，但量的是「逐字引用比例」，不是值是否正確。

## 3. 定位分析

### 3.1 不能宣稱的新意（已有人先做）

| 我們可能想說的 | 先做的是誰 | 依據 |
|---|---|---|
| 事後檢索證據、只改有問題的地方、量化改了多少 | RARR（2023） | 「Editing for Attribution」任務與 Pres_Lev 保留度指標（RARR §2、圖 1） |
| 把輸出拆成單位逐條驗證再修正 | RAC、FAVA、EVER、FActScore（評估） | RAC 摘要「decomposes … into atomic facts」；FAVA 逐 span 編輯 |
| 用外部工具結果回饋給模型改寫 | CRITIC | CRITIC §3 |
| 驗證時只看 agent 自己取得的工具輸出 | ProvenanceGuard | 摘要「consumes captured MCP traces with … raw tool outputs」 |
| 修改步驟由確定性程式做、判斷交給 LLM | AtomCite（引用頁）、ProvenanceGuard（部分案例） | AtomCite 摘要「applies a deterministic repair policy」；ProvenanceGuard 修復段 |
| 不用模型的確定性出處檢查 | QUIP-Score、CAMS | QUIP §2 Bloom filter n-gram；CAMS 摘要「resolved deterministically from verbatim quotes」 |
| 定位 agent 軌跡中的錯步、並用重放檢驗 | REFLECT、HarnessFix | REFLECT §3；HarnessFix 摘要 |
| 控制「多給東西本身就有效」的對照 | REFLECT（placebo 提示）、AtomCite（compute-matched） | REFLECT 正文 +32.0pp；AtomCite §5 |
| 報告每次方法花多少 token／錢 | REFLECT 附錄 K、HarnessFix Tokens(M)、VeriTrail 附錄 D、SAFE、AtomCite | 見方法卡 |

### 3.2 現有文獻沒有或做得不同的部分（限於上面讀到的範圍）

| 我們的做法 | 文獻現況 | 依據與保留 |
|---|---|---|
| 判定器完全不用模型：空白／格式／「值是否出現在已抓頁」 | ProvenanceGuard 用 NLI＋校準器；RAC／FAVA／EVER／CRITIC／VeriTrail 都用 LLM 判；QUIP 不用模型但量逐字引用、不判單一欄值；AtomCite 判定用 LLM | 讀到的 13 篇中沒有一篇用「值字串是否在 agent 已抓頁」當判定。**D3 是對值比對，會被巧合騙**（同一個數字出現在頁面別處），這是弱點不是優點 |
| 程式強制「未被標的行還原」（行鎖），並記錄還原失誤數 | RARR 只「量」保留度不強制；AtomCite 的 KEEP 是政策輸出；REFLECT 保留前綴是重放的定義 | 結論檔 E3：`row_lock_restore_errors_L=0`、`_R=0` |
| 同數隨機挑行對照（R）與只送回空白行對照（S） | 讀到的文獻沒有這兩種對照；最接近的是 REFLECT 的 placebo 提示與 AtomCite 的 compute-matched | 我們的 L−S +0.36／組、L−R +0.22／組（結論檔），僅此單一領域、單一模型 |
| 判定器分辨力先過門才看修復效果 | 文獻多直接報偵測 F1 或最終指標，沒有「先過門」的預註冊順序 | `PREREG_…` §七；結論檔擋門 460/480 vs 20/1982 |
| 每格 token 含 cache 逐臂報告、成本腿不完整時寫「不可評估」而不插補 | 他人報 token 或美元，但沒看到「資料缺就不報」的規則 | 結論檔限制 8、9 |
| 驗收結果與行為紀錄放在同一條可查核的簽章鏈 | ProvenanceGuard、TRACER、VeriTrail 都做出處／追溯，但**都沒有簽章或雜湊鏈**；綜述分類有「execution provenance」，我沒讀完全文，不能排除其中有人做 | 這一點超出本批實驗，只是產品層差異 |

### 3.3 與每篇的相同與不同（一句話版）

- RARR：同＝事後、證據導向、限縮修改；異＝RARR 自己檢索、PaLM 判定，我們只用 agent 已抓頁、程式判定、程式行鎖。
- RAC：同＝細粒度驗證後只修錯處；異＝RAC 判定用 LLM，對照只有不修的基線。
- CRITIC：同＝外部訊號回饋改寫；異＝CRITIC 整份重寫、無行鎖。
- REFLECT：同＝確定性檢查最終對錯、限定介入位置；異＝REFLECT 定位的是軌跡步驟且主設定給 oracle 答案，我們判定器不看答案、定位的是報告行。
- HarnessFix：同＝從失敗軌跡找責任處、範圍受限的修補、迴歸驗收；異＝它改 harness 檔，我們改輸出行。
- ProvenanceGuard：同＝只看 agent 已取得的工具輸出、擋下後修、部分確定性改寫；異＝它判「出處是否歸對」用 NLI，我們判「值在不在頁中」用字串。
- VeriTrail：同＝追溯到產生錯誤的中間步；異＝只偵測不修，全用 LLM。
- TRACER：同＝每條主張連到工具觀察；異＝訓練時做、要改模型權重。
- FAVA／EVER／CoVe：同＝偵測後編輯；異＝都靠模型自己或微調模型判定。
- FActScore／SAFE：評估器，不是修復；可借其「原子單位＋外部證據」評分口徑。
- AtomCite：同＝LLM 判、程式修的分工（方向與我們事後 E-b 相反：E-b 是程式判、程式換），且有 compute-matched 對照；異＝它修引用頁，不修值。
- QUIP-Score／CAMS：同＝確定性出處檢查；異＝QUIP 是語料層 n-gram 比例，CAMS 是生成時構造。

## 4. 這些文獻對我們實驗設計的質疑與可借用的對照臂

**質疑**
1. **「模型重寫」這一步值不值得**：AtomCite 用程式修；我們自己的事後擷取（`POSTHOC_DETERMINISTIC_EXTRACT.md`）在 `fetched` 頁池下 E-a 填出 2705/2818 行全對、整份全對 142/156，E-b（只換被標行）133/156，都高於 L 的 119/156。這是**事後、為單一任務族寫的專用解析器**，不是預註冊比較，但它直接質疑 L 的主張範圍：在這個任務族，「找到頁之後」最強的不是模型改寫。
2. **單一領域、單一模型**：文獻多跑 3–5 個模型（HarnessFix 5 個、RAC 5 個、AtomCite 3 家）。我們只有 `qwen/qwen3.5-9b`、只有足球表（結論檔限制 1、2）。
3. **D3 的巧合比中**：VeriTrail、ProvenanceGuard 都花力氣處理「證據在別處也支持」的情況；我們的 D3 只看值字串在不在頁中，會漏掉「值存在但屬於別列」。擋門的 20/1982 正確行被標是一面，**錯行沒被標的 20/480** 是另一面，需另外描述這 20 行的形狀。
4. **R 不是「純隨機」**：R 保留全部空白行再隨機補足（結論檔限制 5），所以 L−R 量的是「判定器挑有填行」勝過隨機挑有填行，不是整個判定器勝過隨機。
5. **成本口徑**：REFLECT、AtomCite 用同一模型同一單位比 token；我們 c0 抓頁 token 不含 cache、F／L 含 cache（限制 9），E5 成本腿本來就不可比。

**可借用的對照臂（只是設計建議，本輪不跑、不改凍結檔）**
- **placebo 片段臂**（借 REFLECT）：送回同數行，但附**別頁**或同頁無關段的片段；分出「片段內容」與「多給上下文」的效果。
- **compute-matched 臂**（借 AtomCite）：S 加上與 L 同額的額外 token／回合（例如整份重新檢查），把 S 的 token 補到與 L 同量。
- **oracle 定位臂**：用答案鍵直接標真正錯的行，量判定器與完美定位之間的差距（上限參考，只描述）。
- **確定性替換臂預註冊化**（借 AtomCite 的分工，或直接把 E-b 正式化）：判定器標行後由程式從頁面擷取替換，與 L 同場比較；必須在看結果前凍結解析規則。
- **保留度指標**（借 RARR Pres_Lev）：除了行鎖還原失誤數，另報被標行以外的字元級改動量，讓 R 與 L 的「改了多少」可比。
- **NLI 判定器對照**（借 ProvenanceGuard 的基線）：同一批行用 MiniCheck／AlignScore 類判定器標，比較與 D3 的被標率。這需要呼叫模型，本輪不做。

## 5. 不確定與沒查到的事

1. 第 11 項：查無完全吻合；AtomCite 是最接近的候選，不能確認就是交辦方說的那篇。
2. REFLECT 的 ICML 2026 FAGEN 工作坊接受，只是 PDF 自述，工作坊網站未查。
3. VeriTrail 的 ICLR 2026、FAVA 的 COLM：只來自 OpenReview 搜尋 API 的 venue 欄位；條目頁當天被機器人驗證擋住，未開啟；FAVA 的 COLM 年份未核。
4. EVER：只查到 arXiv 與一筆 ACL ARR 投稿紀錄，正式出版處查不到。
5. QUIP-Score 論文的會議出處未核；RARR、CRITIC、CoVe、FActScore、SAFE、CAMS、AtomCite、EVER 的作者單位未從 PDF 核（表中只列作者名）。
6. 綜述（arXiv:2606.04990v6，約 3.4 萬字）沒有讀完，不能排除其中提到把驗收結果與行為紀錄放在同一條簽章鏈的工作。
7. HarnessFix 有 v1、v2，本文只讀 v2；ProvenanceGuard 有 v1–v3，只讀 v3；RAC 的 arXiv v1 與 Findings 版只比對了標題，正文差異未比。
8. 表格內數字因 PDF 轉文字攪亂，一律未引用；需要表格數字時要回原 PDF 逐格核對。
9. 文獻中「沒看到」的項目只限於上述各篇我讀到的節，不是整個領域的檢索結論；市場調查（PR #116）的範圍與本文不同。
