# 題目 C：定位後修復、回饋迴圈，以及「讓程式做而不是讓模型做」——文獻缺口調查（2026-11-30）

- 文件性質：只寫文件；不呼叫模型、不重跑實驗、不改任何既有檔、不動 bd 票。查閱日期一律 2026-11-30。
- 機器可讀版：`docs/research/GAP_C_LOCATE_REPAIR_PROGRAM_20261130.json`（逐篇查證欄位，與下表同一份資料產生）。
- 我們自己的結果只引用下列檔案（`auto/redo` 分支），數字照抄；文中標「換算」的比例是我用檔內分子分母自己除的：
  - `decisions/conclusions/CONCLUSION_20261129_LOCAL_REPAIR_FORMAL.md`、`CONCLUSION_20261130_LOCAL_REPAIR_REPLICATION.md`
  - `ops/redo/audit/repair_formal_20261129/posthoc_deterministic_extract/`（`POSTHOC_DETERMINISTIC_EXTRACT.md`、`RULES_v1.md`）、`posthoc_review_load/REVIEW_LOAD_FORMAL.md`
  - `ops/redo/audit/repair_replication_20261130/posthoc_deterministic_extract/NOTE.md`、`posthoc_review_load/REVIEW_LOAD_REPLICATION.md`
  - PR #120 分支 `research/lit-evidence-guided-repair` 的 `docs/research/LIT_EVIDENCE_GUIDED_REPAIR_20261130.md`（其 16 篇不重查，本文以「PR#120」標註引用）

## 0. 閱讀方式與限度

1. 每篇都從 arXiv 下載 PDF（ACL Anthology 兩篇另開條目頁核標題），以 pypdf 轉純文字後讀**摘要、引言**，其餘以關鍵字定位到段落再讀該段；「讀了哪幾節」逐篇照實列。只讀了摘要（含引言第一段）的標「只讀摘要」。**沒有逐頁通讀任何一篇。**
2. 表格經 PDF 轉文字常攪亂；數字只取正文句子、摘要或我能在轉出文字中對上列名的表格列（AutoScraper 主表、NEXT-EVAL 表 2、Bo Chen 表 4），其餘表格數字不引用。
3. **出處欄位的可查核程度分三級**：(a)「ACL Anthology 頁標題已開」或「PDF 內出版資訊」＝我看到正式出處的字樣；(b)「arXiv 註記／jref 自述」＝作者在 arXiv 自己寫的接受資訊，未到會議網站核；(c)「依常見引用／未核」＝我記得的會議名，**本次沒有任何頁面核到**，請當作未知。OpenReview、ACM DL 當天分別回 307 轉址與 403，沒有用上。
4. arXiv 查詢 API 多次回 429，關鍵字搜尋因此不完整；「沒查到」只代表我這次的搜尋與閱讀範圍，不是整個領域的結論。
5. 共 47 篇（2024–2026 年 31 篇；綜述 3 篇），另引用 PR#120 已查的 RARR、REFLECT、AtomCite、ProvenanceGuard、CRITIC 等。

## 1. 一頁結論

**直接回答擁有者：「閘門／判定器＋回饋修復」這個大方向已經被做得很完整，沒有大片空白；剩下的是幾條窄縫，其中兩到三條我們的條件剛好做得了。**

**已經被做到什麼程度**

| 子題 | 現況 | 代表文獻 |
|---|---|---|
| 回饋修復的效益與極限 | 有共識：增益主要來自**可靠的外部訊號**；沒有外部訊號的自我批評常無效甚至變差；比較時要對「同預算重抽」 | C01、C05、C06、C07、C45 |
| 定位→修補兩階段 | 程式修復的標準流程；「給 oracle 位置 vs 實際定位」已被量過很多次，連「隨機位置」對照都有 | C08、C16–C25、C47 |
| 受限編輯／保留度 | 已有保留度指標（PR#120 的 RARR Pres_Lev；C29 超額 Levenshtein）、行段限定編輯（C26）、保留感知訓練（C30） | C26–C30 |
| 驗證器在迴圈 | 有立場框架（C31 LLM-Modulo）、實作（C26 linter 擋編輯、C33 規則品質檢查＋結構化回饋） | C26、C31–C33 |
| LLM 寫擷取程式 vs LLM 逐筆擷取 | 2023 年已有系統性比較（C34 Evaporate，16 個設定、4 個 LLM）；網頁爬蟲生成（C35）、混合管線（C36）、設定檔生成（C33） | C34–C39 |

**還剩什麼沒人做或沒做好（限於本次讀到的範圍）**

1. **修復階段「誰來修」的預註冊比較**：同一個判定器旗標、同一個行鎖下，比「模型重寫」與「程式擷取替換」。文獻比的是整份擷取（C34、C39）或整個爬蟲（C35），沒看到只換被標行的比較；我們的 E-b 是事後、人寫規則，還不是這個比較。
2. **10B 以下本機模型自己寫擷取程式**：C34 只用 API 大模型；C35 最小的開放模型 Phi-3-medium（約 14B）可執行正確率只有 24.06（GPT-4-Turbo 71.56）；C38 的 0.6B 模型不寫程式，是逐頁輸出再由程式回溯節點。**沒有看到 ≤10B 模型寫解析程式、再以不看答案的判定器篩選的研究。**
3. **把「定位」「片段內容」「多一輪」三個成分在同預算下拆開**：C08 有隨機位置基線、C25 有同 token 填充與錯配負例、C13 與 PR#120 的 REFLECT 有安慰劑，但都在推理或程式任務；在表格擷取、判定器不看答案的設定下沒看到。
4. **判定器漏網錯的殘留量與人工複核負擔**：文獻多報最終正確率或 token，沒看到「修完後人只需打開哪些份、會放過多少錯份」這種量（C23 量的是 token 節省）。我們的事後分析已有描述性數字，但沒有預註冊。

**以我們的條件（小型本機模型、不用模型的判定、預註冊對照、agent 執行紀錄）真的有條件做的**：第 1、2 條（同一實驗，見 §4 實驗一）、第 3 條（§4 實驗二）。第 4 條只要把現有描述性分析寫進下一份預註冊即可，不必另開實驗。

**四個指定問題的短答**

- **(i)「專用解析程式比模型重寫好」早就有人系統性量過嗎？** 有，但結論是**有條件的**，而且有一部分與我們相反。C34 量到：LLM 寫的**單一**函式比 LLM 逐份擷取低 13.8 F1（24.9%），**多候選函式＋弱監督聚合**才反超 10.1 F1；文件數超過約 40 份時程式較省。C39：**通用**啟發式（MDR）F1 0.083，遠輸 LLM（0.957）。C33：設定檔＋固定執行換到零執行 token，但一次品質只算中等。綜合起來：**程式贏**的條件是頁面同一模板、記錄多、程式經過驗證或多候選篩選；**模型贏**的條件是版式異質、文件少、程式是單一且沒驗證。我們的 E-a／E-b 是**人看過頁面結構後為單一模板寫的規則**（`RULES_v1.md`），而且答案鍵可能與表格同源（`NOTE.md` 自述未查證），所以它是上限參考，**不能**讀成「程式擷取勝過模型」的一般結論。
- **(ii)「判定器標行＋程式或模型修」有沒有成熟框架與最佳實踐？** 程式修復領域有成熟的三階段（C20 Agentless：定位→修→驗；C21、C47）。可整理出的做法：用 sound 的外部驗證器、不用模型自評（C05–C07、C09、C45）；把錯誤位置交給修復者（C08、C12）；限定可改範圍並量保留度（C26、C29、PR#120 RARR）；擋下不合格的編輯再重試（C26）；比較時放同預算重抽（C01、C05）與填充／安慰劑對照（C13、C25）。**表格／資料擷取的「行級判定器＋行鎖」沒有看到標準框架**；最接近的是 C33（規則檢查＋結構化回饋，但改的是設定檔）與 PR#120 的 AtomCite（LLM 判、程式修）。
- **(iii) 同數隨機挑選的對照有先例嗎？定位的價值多大？** 有先例：C08 的「隨機選錯誤位置再回溯」基線（隨機也有提升，但明顯小於真位置）；C25 的同 token 填充對照與同 repo 錯配負例；C13 的去內容安慰劑。定位的價值幅度差很大：C23 在議題文字已有位置線索時，gold 位置只 +0.8–4.6pp；C25 oracle 定位在 SWE-bench Lite 是 84→121、88→129、98→117 題（換算：以 Lite 300 題計 +6.3～+13.7pp）；C24 檔層定位對無檔基線 15–17×。我們的 L 對 R 整份全對是 119 vs 102／156（換算 +10.9pp）與 125 vs 99／160（換算 +16.3pp），落在 C25 的範圍內；與 C23 的「輸入越缺位置線索、定位越有用」一致——我們的初稿本身沒有任何「哪行錯」的線索。
- **(iv) 讓小模型自己寫解析程式再執行可行嗎？** 文獻**沒有直接回答 ≤10B**。間接證據偏負面：C35 的 14B 開放模型生成爬蟲遠差於大模型；C10、C09、C04 都說小模型做不好自我回饋；C13 在 0.5–1.5B 上錯誤內容不勝安慰劑；C29 說模型變大不會單調改善編輯品質。偏正面的是：C38 的 0.6B 在剪枝＋節點回溯下表現好（但不是寫程式）；C34 指出「多候選＋用不看答案的一致性篩選」能把單一函式的弱點補回來——**這正好是我們的判定器可以扮演的角色**。所以可行性是未知，值得用一個小實驗量（§4 實驗一）。

## 2. 分類文獻表

每格依序：正式出處與年份（可查核等級見 §0 第 3 條）、讀了哪幾節、訊號／判定者、任務與指標、模型（是否有 10B 以下本機可跑模型）、成本或人力數字、主要結論、作者自己承認的限制。查閱日期全部是 2026-11-30。

### A. 自我修復與回饋迴圈的效益與極限（15 篇）

| # | 文獻 | 出處／可查核等級 | 讀了哪幾節 | 訊號／判定者 | 任務・指標 | 模型（≤10B？） | 成本／人力數字 | 主要結論 | 作者承認的限制 |
|---|---|---|---|---|---|---|---|---|---|
| C01 | [Is Self-Repair a Silver Bullet for Code Generation?](https://arxiv.org/abs/2306.09896) | ICLR 2024，2024；arXiv v5 註記自述（OpenReview 條目頁未開） | 摘要、§1、§3–4 設定與結果段、§5 Limitations、附錄 A（pass@t 定義） | 單元測試結果＋模型寫的錯誤說明／測試（程式）判對錯；回饋由 LLM 或人寫 | HumanEval、APPS（隨機 300 題）；pass rate 對同樣本數／同 token 數的 i.i.d. 抽樣基線（pass@t） | Code Llama、GPT-3.5、GPT-4（有 Code Llama；正文未在我讀到的段落寫出參數量） | pass@t 以生成 token 數計；例：一組設定（最多 22 個樣本）修復版只有同預算 pass@22 基線的 0.97× | 把修復成本算進去後，增益常常不大、子集間差異大、有時沒有；把回饋換成更強模型或人寫，增益明顯變大——瓶頸在「回饋（找錯）品質」 | 為省算力，從單一大型修復樹重抽樣 bootstrap，可能引入統計假象 |
| C02 | [Teaching Large Language Models to Self-Debug](https://arxiv.org/abs/2304.05128) | ICLR 2024（依常見引用），2023；未核（arXiv v2 無會議註記） | 摘要、§5 模型設定段（關鍵字定位） | 執行結果、單元測試、模型自己的程式解說（rubber duck）／LLM 自己（可配測試） | Spider（無測試）、TransCoder、MBPP；accuracy | code-davinci-002、gpt-3.5-turbo、gpt-4、StarCoder 15.5B（否（最小 15.5B）） | 摘要：Spider +2–3%、最難一級 +9%；有測試時最高 +12%；回饋與重用失敗預測提升抽樣效率 | 有單元測試時自我除錯增益較大；沒有測試時靠模型解說仍有小幅增益 | 未讀到專節 |
| C03 | [Reflexion: Language Agents with Verbal Reinforcement Learning](https://arxiv.org/abs/2303.11366) | NeurIPS 2023（依常見引用），2023；未核 | 摘要、§3–4 開頭（只讀摘要） | 環境回饋（純量或文字；外部或模型自擬）／LLM 自己反思；程式任務用自寫測試 | 決策、推理、程式；HumanEval pass@1 | GPT-4 等（未逐一核）（未核） | 未見 | HumanEval pass@1 91%（對 GPT-4 80%） | 記憶上限 Ω 受上下文長度限制 |
| C04 | [Self-Refine: Iterative Refinement with Self-Feedback](https://arxiv.org/abs/2303.17651) | NeurIPS 2023（依常見引用），2023；未核 | 摘要、弱模型段（關鍵字定位） | 模型自己的回饋／同一個 LLM | 7 項任務；人評與自動指標 | GPT-3.5、GPT-4；另試 Vicuna-13B（否（最小 13B）） | 未見成本數字 | 平均約 +20% 絕對；Vicuna-13B「能產生初稿，但在回饋與修正上很吃力」 | 弱模型做不好回饋步驟（作者自述） |
| C05 | [Large Language Models Cannot Self-Correct Reasoning Yet](https://arxiv.org/abs/2310.01798) | ICLR 2024，2024；arXiv v2 註記自述 | 摘要、§1、§3–4、表 1、表 7 | 無外部訊號（intrinsic）vs 使用 oracle 標籤／LLM 自己 | GSM8K 等推理；accuracy | GPT-3.5、GPT-4 等（否） | 同回應數比較：GSM8K 自洽 6 次 85.3 vs 多代理辯論 83.2 | 前人增益多來自 oracle 標籤；拿掉 oracle 後自我修正會變差；在同等推論成本下不如自洽（self-consistency） | — |
| C06 | [GPT-4 Doesn't Know It's Wrong: An Analysis of Iterative Prompting for Reasoning Problems](https://arxiv.org/abs/2310.12397) | arXiv 預印本，2023；無會議出處 | 摘要、§3 設定、回饋型態段 | 自我批評 vs 必定正確的外部驗證器（graph coloring）／LLM 或程式驗證器 | 圖著色；正確率 | GPT-4（否） | 比較「只說對錯／第一個錯／全部錯」三種回饋，量「用到多少資訊」vs「只是多了 4 次嘗試」 | 疊代提示的效果大多來自正確解本就在 top-k、被外部驗證器挑出；自我批評無效 | 單一領域 |
| C07 | [On the Self-Verification Limitations of Large Language Models on Reasoning and Planning Tasks](https://arxiv.org/abs/2402.08115) | ICLR 2025（C13 引用為 ICLR 2025），2024；未核（arXiv 未註記） | 摘要、§1（只讀摘要） | 自我批評 vs 外部 sound verifier／LLM 或程式 | Game of 24、Graph Coloring、STRIPS 規劃 | GPT-4（否） | 未見 | 自我批評下表現崩落；外部 sound verifier 明顯增益；「只要用 sound verifier 重新提示」就保有大部分好處——批評內容本身貢獻小 | — |
| C08 | [LLMs cannot find reasoning errors, but can correct them given the error location](https://aclanthology.org/2024.findings-acl.826/) | Findings of ACL 2024，2024；ACL Anthology 頁標題已開（2024.findings-acl.826） | 摘要、§2–5、§4.1–4.2（含隨機定位基線）、Limitations | 錯誤位置（oracle 或小分類器）／找錯：LLM 或訓練的小分類器；修：同一 LLM 從錯步重生成 | BIG-Bench Mistake（2186 條 CoT 軌跡、5 任務）；找錯準確率、回溯後答案正確率 | PaLM 2 Unicorn（生成與修）；找錯評測 GPT-4-Turbo、GPT-4、GPT-3.5-Turbo、Gemini Pro（找錯分類器為小模型（未核參數）） | 未見 | LLM 找錯差；給定錯誤位置的回溯修正可提升 5 任務；**隨機選位置的基線也有提升，但明顯小於真位置**；步數少的任務隨機更容易命中；用域外資料訓練的小分類器找錯勝過提示大模型 | 任務人工、不貼近實務；樣本為偏斜抽樣，未在原 BIG-bench 全集上做回溯 |
| C09 | [Small Language Models Need Strong Verifiers to Self-Correct Reasoning](https://arxiv.org/abs/2404.17140) | Findings of ACL 2024，2024；arXiv v2 註記自述 | 摘要、§1、設定段 | 驗證器（自訓練或 GPT-4／oracle 模擬）／學到的驗證器／GPT-4／oracle | 數學與常識推理 5 資料集 | LLaMA-2-13B-chat、Gemma-7b-it（是（Gemma-7b-it）） | 未見 | 小模型（≤13B）可經自產資料微調學會修正，但**要有強驗證器**才有效；自己當驗證器弱 | — |
| C10 | [Self-Correcting Code Generation Using Small Language Models (CoCoS)](https://arxiv.org/abs/2505.23060) | Findings of EMNLP 2025，2025；arXiv v3 註記自述 | 摘要、§5.2 Observed limitations、模型設定段 | 多輪程式修正的獎勵（測試）／RL 訓練的小模型自己 | MBPP、HumanEval | Qwen2.5-1.5B（另含 1B 級）（是） | 未見 | 小模型在提示式（Self-Refine、SETS）與訓練式（SCoRe）自我修正下都缺乏反思修訂；SCoRe 在小模型上訓練崩潰；CoCoS 1B 級 +35.8%（MBPP）、+27.7%（HumanEval） | 既有訓練法假設模型已有足夠自我修正能力 |
| C11 | [Training Language Models to Self-Correct via Reinforcement Learning (SCoRe)](https://arxiv.org/abs/2409.12917) | ICLR 2025（依常見引用），2024；未核 | §5 方法段、圖 1 說明 | RL 獎勵／模型自己 | MATH、HumanEval | Gemini 1.0 Pro、1.5 Flash（否） | 未見 | 標準 RL 會塌成不修正；兩階段＋獎勵加成才學到修正 | — |
| C12 | [Debug like a Human: A Large Language Model Debugger via Verifying Runtime Execution Step-by-step (LDB)](https://arxiv.org/abs/2402.16906) | Findings of ACL 2024（依常見引用），2024；未核（arXiv 註記 Preprint） | 摘要、實驗設定與主表段 | 執行時逐 basic block 的中間值／LLM 判斷每塊對錯 | HumanEval、MBPP、TransCoder；Pass@1 | GPT-3.5、CodeLlama-34B、StarCoder-15B（否） | 未見 | 把錯誤定位到區塊比整段回饋好：CodeLlama HumanEval 49.4→55.5（Self-Debug 解說版 53.0）；StarCoder 上 Self-Debug 解說版 −0.6 | — |
| C13 | [Form, Not Content? A Preregistered, Placebo-Controlled Evaluation of Learned Error-Conditioned Self-Repair Through Prompts and Weights in Frozen Small Code Models](https://arxiv.org/abs/2607.12962) | arXiv 預印本，2026；無會議出處 | 摘要、設計總表、外部效度段 | 執行反例（錯誤內容）vs 安慰劑（去內容／錯配）／測試；修復由同一小模型 | HumanEval+／MBPP+（EvalPlus）、BigCodeBench；「解鎖」題數 | Qwen2.5-Coder 0.5B／1.5B、DeepSeek-Coder 1.3B（Ollama，單張 6GB 筆電 GPU）（是） | 每臂每單位 4 次生成，預算對齊 | **預註冊＋安慰劑**：提示通道下去內容安慰劑解鎖 12 題、真錯誤內容 10 題（40 題抗性帶）→機制為零；權重通道 8–8 平手（p=1.0）；作者明說不是等價證據 | 模型 0.5–1.5B、零通過池、只有 Python；單一作者 |
| C14 | [Scaling LLM Test-Time Compute Optimally can be More Effective than Scaling Model Parameters](https://arxiv.org/abs/2408.03314) | ICLR 2025（依常見引用），2024；未核 | 摘要、圖 1 說明（只讀摘要） | PRM 驗證器、修訂模型／學到的驗證器 | MATH | PaLM 2-S*（否） | FLOPs 對齊比較 | 修訂（序列）與平行抽樣的最適配比隨題目難度而變 | — |
| C15 | [Large Language Monkeys: Scaling Inference Compute with Repeated Sampling](https://arxiv.org/abs/2407.21787) | arXiv 預印本，2024；未核 | 摘要、圖 1（只讀摘要） | 自動驗證器（測試）或多數決／獎勵模型／程式或模型 | SWE-bench Lite 等；coverage | DeepSeek-Coder-V2-Instruct 等（未核） | SWE-bench Lite 1 次 15.9%→250 次 56% | 有自動驗證器時重抽很有效；沒有時多數決與獎勵模型在數百次後持平 | — |

### B. 定位→修補兩階段與定位的價值（10 篇）

| # | 文獻 | 出處／可查核等級 | 讀了哪幾節 | 訊號／判定者 | 任務・指標 | 模型（≤10B？） | 成本／人力數字 | 主要結論 | 作者承認的限制 |
|---|---|---|---|---|---|---|---|---|---|
| C16 | [Practical Program Repair in the Era of Large Pre-trained Language Models](https://arxiv.org/abs/2210.14179) | ICSE 2023，2023；arXiv jref 自述 | 摘要、評測設定段、§VI Threats | 完美錯誤定位（已知修補位置）＋測試／測試 | Defects4J 1.2/2.0、QuixBugs；修好題數 | 多個 PLM（未逐一核）（未核） | 未見 | 以「完美錯誤定位」為偏好比較設定，等於把定位從修復評測中拿掉 | 人工驗證語意正確；訓練資料洩漏 |
| C17 | [Keep the Conversation Going: Fixing 162 out of 337 bugs for $0.42 each using ChatGPT (ChatRepair)](https://arxiv.org/abs/2304.00385) | ISSTA 2024，2024；arXiv jref 自述 | 摘要、基線與定位設定段 | 測試失敗訊息（對話回饋）／測試 | Defects4J、QuixBugs；修好題數 | ChatGPT（否） | 每題約 $0.42 | 對話式回饋修復勝直接抽樣基線；同樣假設完美錯誤定位 | — |
| C18 | [You Cannot Fix What You Cannot Find! An Investigation of Fault Localization Bias in Benchmarking Automated Program Repair Systems](https://arxiv.org/abs/1812.07283) | ICST 2019（依常見引用），2019；未核 | 摘要（只讀摘要） | 頻譜式錯誤定位（SBFL）設定／— | Defects4J；修好題數 | 非 LLM（kPAR 等）（不適用） | 未見 | 常用 FL 只能定位 Defects4J 一部分錯；以修好題數比較 APR 會被 FL 設定偏誤誤導 | — |
| C19 | [SWE-bench: Can Language Models Resolve Real-World GitHub Issues?](https://arxiv.org/abs/2310.06770) | ICLR 2024，2024；arXiv 註記自述（含 OpenReview id） | 摘要、檢索設定段（BM25 vs oracle） | BM25 檢索 vs「oracle」（參考修補改過的檔）／測試 | SWE-bench；resolve rate | ChatGPT-3.5、GPT-4、Claude 2、SWE-Llama 7B/13B（是（SWE-Llama 7B）） | BM25 下 Claude 2 1.96%；27k 上限時約 40% 例子 BM25 取回 oracle 檔的超集 | oracle 檔案設定明顯好於 BM25（表格數字未引用） | oracle 檔不必然包含所有所需上下文 |
| C20 | [Agentless: Demystifying LLM-based Software Engineering Agents](https://arxiv.org/abs/2407.01489) | FSE 2025（依常見引用），2024；未核（arXiv 未註記） | 摘要、§1、§3 定位段 | 階層式定位（檔→類／函式→編輯位置；LLM＋IR）→多候選修補→測試與重現測試／LLM 定位；測試篩選 | SWE-bench Lite；resolve rate、成本 | GPT-4o（否） | 32.00%（96 題）、每題 $0.70 | 固定三階段（定位、修、驗）不讓 LLM 自主規劃，就達當時開源最佳；多組定位分開修可多修 | SWE-bench Lite 有問題題目，另建 Lite-S |
| C21 | [AutoCodeRover: Autonomous Program Improvement](https://arxiv.org/abs/2404.05427) | ISSTA 2024，2024；arXiv 註記自述 | 摘要、§4.4 SBFL 段 | AST 結構化程式搜尋＋SBFL／LLM＋測試 | SWE-bench；resolve rate | GPT-4（未核）（否） | 未在讀到段落核到 | 把程式結構與 SBFL 加進定位，有測試時可再收斂上下文 | — |
| C22 | [A Deep Dive into Large Language Models for Automated Bug Localization and Repair (Toggle)](https://arxiv.org/abs/2404.11595) | Proc. ACM Softw. Eng. 1(FSE) 2024, Art. 66，2024；PDF 首頁 ACM 版權欄（doi 10.1145/3660773） | §1、方法段（關鍵字定位） | token 級錯誤定位／訓練的定位模型 | Defects4J 等 | CodeGPT、CodeGen 等（未逐一核）（未核） | 未見 | 把定位與修補拆兩模型；定位起訖只要包住真位置，修補模型仍能修好 | 定位與修補模型 tokenizer 不一致會損精度 |
| C23 | [From Finding to Fixing: How Useful is Fault Localization for Agentic Program Repair?](https://arxiv.org/abs/2610.25826) | arXiv 預印本，2026；無會議出處 | 摘要、§1、表 2 設定、§4.2–4.3、§6 Threats | 6 種 FL 方法輸出、gold 檔／符號、bug 成因描述／LLM agent 修；測試判 | SWE-bench Verified、Defects4J v3.0.1、SWE-bench Multimodal、Pro；pass@1、修復 token、步數 | GPT-5.6 Luna、DeepSeek-v4 Flash、Gemini 3.1 Flash Lite（否） | 16,248 條軌跡；準確定位最多省 39.2% 修復 token，但 FL 方法本身常花得比省得多；人工分析 160 條 | FL 方法不穩定提升修復；**定位準確度越高不一定修得越多**；gold 檔／符號只 +0.8–4.6pp；議題文字的位置線索越少，FL 越有用（拿掉線索後 gold 檔增益 0.8→4.0pp）；成因描述比位置再多加分；單一參考修補當定位標準不足 | 人工分析主觀；LLM 隨機性 |
| C24 | [On the Role of Fault Localization Context for LLM-Based Program Repair](https://arxiv.org/abs/2604.05481) | arXiv 預印本，2026；無會議出處 | 摘要、§1（只讀摘要） | 檔／元素／行三層定位上下文的 61 種組態／LLM 修；測試判 | SWE-bench Verified 500 題 | GPT-5-mini（否） | LLM 檢索比結構啟發式用更少檔案與 token | **檔層定位是主因**（對無檔基線 15–17×）；行層上下文擴張常因雜訊變差；更多上下文不一定更好 | — |
| C25 | [Beyond Localization: Recoverable Headroom and Residual Frontier in Repository-Level RAG-APR](https://arxiv.org/abs/2603.29067) | arXiv 預印本，2026；無會議出處 | 摘要、§1–2、§4.2、§5.3.2、§6 Threats | Oracle 定位（gold 前修補片段）、加上下文、**同 token 填充對照**、同 repo 錯配負例／測試 | SWE-bench Lite；Success、File hit／Recall | DeepSeek-V3（主）、GPT-4.1（核對）（否） | token 預算稽核 | Oracle 定位使 Agentless 84→121、KGCompass 88→129、ExpeRepair 98→117，但仍 <50%；多數加上下文條件勝過自己的同 token 填充對照；剩餘「都解不了」前緣仍大 | Oracle 介入保留各系統的 wrapper，不是純定位效果 |

### C. 受限編輯與保留度（5 篇）

| # | 文獻 | 出處／可查核等級 | 讀了哪幾節 | 訊號／判定者 | 任務・指標 | 模型（≤10B？） | 成本／人力數字 | 主要結論 | 作者承認的限制 |
|---|---|---|---|---|---|---|---|---|---|
| C26 | [SWE-agent: Agent-Computer Interfaces Enable Automated Software Engineering](https://arxiv.org/abs/2405.15793) | NeurIPS 2024（依常見引用），2024；未核 | 摘要、§3 介面設計、編輯指令與 linter 段、消融段 | 編輯後 linter（flake8 語法類錯誤碼）／程式（linter）擋下，模型重試 | SWE-bench；resolve rate | GPT-4 等（未逐一核）（未核） | 未見 | 編輯只能替換指定行段（n–m）；**有語法錯的編輯不會被套用**、錯誤訊息回給 agent→「guardrail 可改善錯誤恢復」；檢視窗太小或整檔都會變差 | — |
| C27 | [Coeditor: Leveraging Contextual Changes for Multi-round Code Auto-editing](https://arxiv.org/abs/2305.18584) | ICLR 2024，2024；arXiv v2 註記自述 | 摘要（只讀摘要） | 近期編輯歷史（line diff 格式）／微調模型 | 1650 個 Python 專案提交；exact match | 自訓模型 vs GPT-3.5（未核） | 未見 | 以行 diff 表示編輯，單輪 exact match 34.7→60.4 | — |
| C28 | [Can It Edit? Evaluating the Ability of Large Language Models to Follow Code Editing Instructions](https://arxiv.org/abs/2312.12450) | COLM 2024（依常見引用），2023；未核 | 摘要（只讀摘要） | 編輯指令／測試 | CanItEdit 基準 | 多個開放與封閉模型（有開放模型（未核大小）） | 未見 | 開放與封閉模型在指令編輯上差距大；微調可縮小 | — |
| C29 | [When Models Edit Too Much: On the Fidelity of Minimal Code Edits](https://arxiv.org/abs/2609.04061) | EMNLP 2026 Main，2026；arXiv v2 註記自述 | 摘要、§1、圖 2、模型大小段、Limitations | 已知最小修補（注入 AST 錯誤）／測試＋編輯距離（程式） | BigCodeBench 400 題；Pass@1、超額 Levenshtein、新增認知複雜度 | 前沿模型＋Qwen2.5-Coder 0.5B–32B 系列等開放模型（是） | 未見 | 過度編輯普遍；明示「保留原碼」指令使超額 Levenshtein 0.195→0.131、認知複雜度 −26.6%、Pass@1 +2.3；開放小模型 0.788→0.828、0.176→0.121；模型變大不單調減少過度編輯；SFT 過擬合、RL 域外最好 | 函式級注入錯誤比真實多檔 bug 簡單 |
| C30 | [PAFT: Preservation Aware Fine-Tuning for Minimal-Edit Program Repair](https://arxiv.org/abs/2604.03113) | arXiv 預印本，2026；無會議出處 | 摘要、§1、§2 例子 | 對齊 buggy／fixed 得 token 級保留訊號／測試＋平均編輯距離 | Defects4J、HumanEval-Java；pass@1、AED | DeepSeek-Coder-6.7B 等（是） | 未見 | 對 SFT pass@1 最多 +65.6%、AED 最多 −32.6%；DeepSeek-Coder-6.7B 在 Defects4J pass@1 5.9%→10.1%、AED 中位 61→42 | — |

### D. 驗證器在迴圈中／guardrail 後重試（3 篇）

| # | 文獻 | 出處／可查核等級 | 讀了哪幾節 | 訊號／判定者 | 任務・指標 | 模型（≤10B？） | 成本／人力數字 | 主要結論 | 作者承認的限制 |
|---|---|---|---|---|---|---|---|---|---|
| C31 | [LLMs Can't Plan, But Can Help Planning in LLM-Modulo Frameworks](https://arxiv.org/abs/2402.01817) | ICML 2024（PMLR 235），2024；arXiv jref 自述 | 摘要、§1（只讀摘要） | 外部模型式驗證器（critics）／程式／符號驗證器 | 立場文，無新實驗（就讀到範圍） | —（不適用） | 不適用 | 主張 LLM 當生成器與知識來源，由外部 sound critics 判定、雙向回饋；驗證器的模型本身也可由 LLM 協助取得 | 立場文 |
| C32 | [LEVER: Learning to Verify Language-to-Code Generation with Execution](https://arxiv.org/abs/2302.08468) | ICML 2023，2023；arXiv 註記自述 | 摘要、§1（只讀摘要） | NL＋程式＋執行結果／訓練的驗證器重排序 | 語言→程式（多資料集） | Codex 等（未核） | 未見 | 以執行結果訓練驗證器重排序，勝過只用測試或啟發式 | — |
| C33 | [Making Failure Safe: A Constrained, Verifiable Agent Framework for Open-Web Data Collection](https://arxiv.org/abs/2607.00035) | arXiv 預印本，2026；無會議出處 | 摘要、§1、§6 設定、§7.2 表 4、§8.2 Limitations | 規則式品質檢查（欄位完整、非空、相關、附件、執行）＋結構化回饋修正／規則（程式） | 138 任務＋80 個來源已核任務；品質分、通過率、型別命中 | DeepSeek-V4-Flash（所有 LLM 方法）（否） | 執行階段 LLM token 為零、平均牆鐘時間最低；描述生成：規則模板 0.3184／0.0942、自由 LLM 生成 0.4876／0.5217、本法 0.5369／0.5507 | LLM 只產出有型別的 JSON 採集設定（不是自由程式），由固定 DAG 執行；以「中等的一次品質」換可重用、確定、可查核的執行路徑 | 需求是人工建構；80 任務比較沒有長期重複排程；單一作者 |

### E. LLM 合成擷取程式 vs LLM 逐筆處理（11 篇）

| # | 文獻 | 出處／可查核等級 | 讀了哪幾節 | 訊號／判定者 | 任務・指標 | 模型（≤10B？） | 成本／人力數字 | 主要結論 | 作者承認的限制 |
|---|---|---|---|---|---|---|---|---|---|
| C34 | [Language Models Enable Simple Systems for Generating Structured Views of Heterogeneous Data Lakes (Evaporate)](https://arxiv.org/abs/2304.09433) | PVLDB 17(2):92–105，2023；PDF 內 PVLDB Reference Format（doi 10.14778/3626292.3626294） | 摘要、§1、§3.2–3.3、§4.4.1–4.4.2、未來工作段 | 候選函式在樣本文件上的輸出與 LLM 直接擷取的一致度（弱監督）／LLM＋弱監督聚合（程式） | 16 個設定、5 領域、3 格式（含 SWDE HTML）；Text F1／Pair F1、LLM 處理文件數 | text-davinci-003；另 GPT-4、Claude-V1、Jurassic Jumbo-2-Instruct（否） | LLM 需處理的文件數減 110×；成本交叉點約 40 份文件；Direct 套到 5,500 萬篇 Wikipedia 估 >$110k（gpt-3.5） | **單一合成函式（Code）便宜但比 LLM 逐份擷取（Direct）平均低 13.8 F1（24.9%）**；SWDE 上 Pair F1 低 21.9；**多候選函式＋弱監督聚合（Code+）反超 Direct 10.1 F1**；沒有聚合就不勝 Direct；4 個 LLM 相對關係一致 | 函式成本不應假設為零；未來可把編譯錯誤或高品質 LLM 輸出回饋給函式生成 |
| C35 | [AutoScraper: A Progressive Understanding Web Agent for Web Scraper Generation](https://arxiv.org/abs/2404.12753) | EMNLP 2024，2024；arXiv v2 註記自述 | 摘要、§1、§5.1、主表、Limitation | 在同站多頁上執行產生的 XPath 動作序列（executability：Correct／Prec／Reca／Unex／Over／Else）／程式執行＋與標註比對 | SWDE、Extended SWDE、DS1 | GPT-3.5-Turbo、Gemini Pro、GPT-4o-mini、GPT-4-Turbo；Phi-3-medium、CodeLlama-34B、Mixtral 8×7B、DeepSeek-Coder-33B（否（最小 Phi-3-medium 約 14B）） | 未見具體金額（只說 API agent 時間與金錢成本高） | LLM 生成可重用爬蟲勝 CoT／Reflexion；SWDE Correct：GPT-3.5 CoT 36.75／Reflexion 46.29／AutoScraper 54.84；GPT-4-Turbo AutoScraper 71.56；**Phi-3-medium 只有 24.06**——生成程式的能力對模型大小很敏感 | Limitation 節（只讀到開頭） |
| C36 | [SEED: Domain-Specific Data Curation With Large Language Models](https://arxiv.org/abs/2310.00749) | arXiv 預印本，2023；未核 | 摘要、§1 | —／優化器在 LLM 查詢、向量快取、LLM 產生的程式、以 LLM 標註訓練的小模型間選擇 | 9 資料集、5 種資料整理任務 | GPT 系列（未逐一核）（未核） | 目標是避免每筆都呼叫 LLM | 「LLM 當編譯器」：產生混合管線，能用程式就用程式，必要時才逐筆呼叫 LLM | — |
| C37 | [Can Foundation Models Wrangle Your Data?](https://arxiv.org/abs/2205.09911) | PVLDB 16(4) 2022（依常見引用），2022；未核 | 摘要、§1 | —／LLM 逐筆 | 實體比對、錯誤偵測、schema 比對、轉換、補值 | GPT-3 175B（否） | 未見 | 最大 GPT-3 逐筆提示在 5 項任務達 SoTA（逐筆路線的代表） | 私有與領域資料 |
| C38 | [AXE: Low-Cost Cross-Domain Web Structured Information Extraction](https://arxiv.org/abs/2602.01838) | arXiv 預印本，2026；無會議出處 | 摘要、§1、架構圖、§7 Limitations | DOM 剪枝後的節點；Grounded XPath Resolution 把每個值對回原節點／0.6B 模型產出＋程式回溯節點 | SWDE；token-level F1 | Qwen3 0.6B＋adaptor（是） | 以小模型取代大模型（未見金額） | 0.6B 模型在剪枝後上下文可達 SWDE 零樣本 F1 88.1%；每個值都可追到來源節點（與我們 D3「值在已抓頁中」同類） | 只處理文字與 HTML |
| C39 | [NEXT-EVAL: Next Evaluation of Traditional and LLM Web Data Record Extraction](https://arxiv.org/abs/2505.17125) | arXiv 預印本（Under review），2025；無會議出處 | 摘要、§2、§5.1、表 2、Limitations | XPath 標註；結構感知計分（只允許位置型幻覺）／程式計分 | 合成 MHTML 資料集；P／R／F1、幻覺率 | MDR（啟發式）vs Gemini-2.5-pro-preview（否） | 輸入 token：Flat JSON 116,698、Slimmed HTML 86,084（平均） | 通用啟發式 MDR F1 0.0830；LLM 用 Flat JSON F1 0.9567、幻覺 0.0305，用 Slimmed HTML F1 0.1014、幻覺 0.9146——**通用規則（非站點專用）輸給 LLM**，LLM 對輸入格式極敏感 | 只測一個 LLM；剪枝可能丟線索 |
| C40 | [PAL: Program-aided Language Models](https://arxiv.org/abs/2211.10435) | ICML 2023（依常見引用），2022；未核 | 摘要（只讀摘要） | 直譯器執行／程式 | 13 項數學／符號任務 | Codex 等（否） | 未見 | LLM 只負責拆解成程式，計算交給直譯器 | — |
| C41 | [Program of Thoughts Prompting](https://arxiv.org/abs/2211.12588) | TMLR 2023，2022；arXiv 註記自述 | 摘要（只讀摘要） | 直譯器執行／程式 | 5 個數學、3 個金融 QA | Codex 為主（否） | 未見 | 對 CoT 平均約 +12% | — |
| C42 | [Binding Language Models in Symbolic Languages (Binder)](https://arxiv.org/abs/2210.02875) | ICLR 2023，2022；arXiv 註記自述 | 摘要（只讀摘要） | SQL／Python＋LM API 執行／程式＋LM | WikiTableQuestions、TabFact | Codex（否） | 未見 | 表格 QA：把可程式化部分交給 SQL、其餘交給 LM 呼叫；輸出程式利於人除錯 | — |
| C43 | [Code as Policies: Language Model Programs for Embodied Control](https://arxiv.org/abs/2209.07753) | ICRA 2023（依常見引用），2022；未核 | 摘要（只讀摘要） | 感知 API 輸出／程式 | 機器人控制 | code-writing LLM（未核）（否） | 未見 | LLM 寫出可重組 API 的政策程式，由程式執行 | — |
| C44 | [Executable Code Actions Elicit Better LLM Agents (CodeAct)](https://arxiv.org/abs/2402.01030) | ICML 2024，2024；arXiv 註記自述 | 摘要（只讀摘要） | 直譯器執行結果／程式 | API-Bank 與自建基準 | 17 個 LLM（含開放模型，未核大小）（未核） | 未見 | 以可執行 Python 為動作，成功率最多高 20% | — |

### F. 綜述（3 篇）

| # | 文獻 | 出處／可查核等級 | 讀了哪幾節 | 訊號／判定者 | 任務・指標 | 模型（≤10B？） | 成本／人力數字 | 主要結論 | 作者承認的限制 |
|---|---|---|---|---|---|---|---|---|---|
| C45 | [When Can LLMs Actually Correct Their Own Mistakes? A Critical Survey of Self-Correction of LLMs](https://aclanthology.org/2024.tacl-1.78/) | TACL 12:1417–1440 (2024)，2024；ACL Anthology 頁標題已開（2024.tacl-1.78） | 摘要、§1 研究問題摘要段 | 綜述／— | 綜述 | —（—） | — | (1) 沒有前人工作在一般任務上以「提示出來的 LLM 回饋」成功自我修正；(2) 有可靠外部回饋的任務效果好；(3) 大規模微調可行，小資料未探索；(4) 少數任務特別適合 | — |
| C46 | [Automatically Correcting Large Language Models: Surveying the landscape of diverse self-correction strategies](https://arxiv.org/abs/2308.03188) | TACL 2024（依常見引用），2023；未核（arXiv v2 註記 Work in Progress） | 摘要（只讀摘要） | 綜述／— | 訓練時、生成時、事後修正分類 | —（—） | — | 把自我修正分為訓練時／生成時／事後三類 | — |
| C47 | [A Systematic Literature Review on Large Language Models for Automated Program Repair](https://arxiv.org/abs/2405.01466) | TOSEM 2026，2024；arXiv v4 註記自述 | §2.1 修復流程段 | 綜述／— | APR 流程：定位→修補生成→驗證 | —（—） | — | LLM-APR 已轉向 repo 級；從非正式報告準確定位是關鍵難點 | 綜述未讀完 |

另引用 PR#120 已查證、本文不重查的：RARR（Pres_Lev 保留度）、REFLECT（安慰劑提示對照）、AtomCite（LLM 判、確定性修；compute-matched 對照）、ProvenanceGuard（只看 agent 已取得的工具輸出）、CRITIC（工具回饋改寫）。

## 3. 對我們結果的直接質疑

### 3.1 誰已經說過同樣的事

| 我們的事後發現或主張 | 誰已經說過 | 差在哪 |
|---|---|---|
| 專用解析程式直接填，比模型重寫好（E-b 133/156 vs L 119/156；複製批 147/160 vs 125/160） | C34：程式化擷取便宜、擴充性好；C33：確定性執行路徑；C40–C42：把計算／查表交給程式 | C34 的結論是**單一**程式不如模型，要多候選＋聚合才反超；我們的規則是人寫的，不是模型寫的，不能直接對比 |
| 判定器漏掉的錯，修復後仍在（正式批未被標錯行 20 行、複製批 19 行，修後同數） | C08、C05、C45：瓶頸在「找錯」不在「改錯」；C01：回饋品質是瓶頸 | 在我們的設計裡這是**行鎖的直接後果**（未標行不准改），不是新發現；該講成設計性質，不要講成實驗發現 |
| 判定器標行＋退回重寫比只退空白行好（L−S） | C26（擋下再重試）、C31、PR#120 的 CRITIC、ProvenanceGuard | 已有大量「外部驗證＋回饋」的正面結果；我們的增量只在「判定器不用模型、不看答案、表格行級」這個組合 |
| 定位比隨機挑同數行有用（L−R） | C08 隨機位置基線；C25 填充對照 | 方向相同；我們的貢獻只是在新任務上再量一次 |
| 人要看的量降到一半以下（c0 被標份 66/156、76/160；L 修後 26/156、27/160） | 沒有在讀到的文獻中看到同型量 | C29、C30 談「可審閱性」但量的是編輯距離，不是人工要開幾份 |

### 3.2 誰的結果和我們相反或不一致

1. **C34 Evaporate**：程式（單一函式）比 LLM 逐份擷取差 13.8 F1。與我們「程式好」的方向相反；可能原因是我們的規則由人寫、且只針對一個模板（`RULES_v1.md` 自述），C34 是 LLM 寫、跨 16 個設定。
2. **C39 NEXT-EVAL**：通用 DOM 啟發式（MDR）F1 0.083，遠輸 LLM。提醒：程式贏只在「站點／模板專用」時成立。
3. **C13 PoPE（0.5–1.5B）**：預註冊＋安慰劑下，錯誤內容的回饋不勝去內容的安慰劑。我們用 9B 模型、L−R 為正，方向相反；差別在任務（我們是查表，C13 是零通過的難題程式生成）與回饋型態（我們給行位置與頁面片段，C13 給執行反例）。
4. **C06、C07（Stechly 等）**：批評內容影響小，「只要外部 sound verifier 說錯、再試一次」就保有大部分增益。我們的 S 臂（只退空白行）不等於這個對照；**R 臂**比較接近「多試一次但位置不對」，L−R 為正與他們不衝突，但我們沒有「只說這份有錯、不說哪行」的臂，無法回答他們的問題。
5. **C23**：定位準確度越高不一定修得越多。我們的判定器旗標準確度已高（被標錯行 460/480、714/733），沒有變化範圍可檢驗這一點；不能據此說「判定器越準越好」。
6. **C01、C05 的同預算質疑**：S 與 L 回合數與 token 上限相同（結論檔限制 5），但沒有「同 token 整份重抽、再用判定器挑」的臂；E5 成本腿兩批都「不可評估」。所以「局部修復比重抽划算」目前**沒有資料**。

### 3.3 本身的限制被文獻放大的地方

- **單一模型、單一任務族**（結論檔限制 1–2）：C35、C29 都顯示結果隨模型大小變化很大，C23 用 3 個模型、C25 用 2 個。
- **答案鍵可能與表格同源**（複製批 `NOTE.md`）：程式擷取「填出全對」可能是循環；C39 特別設計「只允許位置型幻覺」的計分來處理這種問題。
- **D3 會被巧合騙**（PR#120 §4 已提）：C38 的節點回溯是比「值字串出現在頁中」更嚴的同類檢查，可當下一版判定器的參考。

## 4. 下一步實驗（最多三個）

GPU 時數：本文**沒有查**正式批的 GPU 時數紀錄，以下只用「相當於正式批中幾個臂的修復輪」表示；換算成小時需讀正式批的執行紀錄。

### 實驗一：修復者比較——模型重寫 vs 小模型自己寫的解析程式 vs 人寫規則（預註冊）

- **要回答的問題**：同一個判定器旗標、同一個行鎖下，讓 `qwen/qwen3.5-9b` 先寫解析程式、程式只填被標行（P-LLM），能不能接近人寫規則（P-human＝凍結的 `RULES_v1`），並勝過模型逐行重寫（L）？
- **為什麼文獻還沒回答**：C34 用 API 大模型、比的是整份擷取；C35 最小 14B、比的是整個爬蟲；沒有人在「修復階段只換被標行」比過，也沒有 ≤10B 模型＋不看答案的篩選（見 §1 第 2 條）。
- **資料與對照**：重用正式批或複製批的 c0 初稿、L 旗標與凍結站頁面，**不需要重跑 agent 抓頁**。臂：S、L（已有）、P-human（已有，E-b 事後值改為預註冊重算）、P-LLM（新）；P-LLM 每組寫 k 個候選程式（例如 k=5），以 C34 的作法用**判定器在 agent 已抓頁上的一致性**挑選或投票（不看答案鍵）。主比較 P-LLM−L；P-human 只當上限描述。必須在看結果前凍結提示詞、k、選擇規則。答案鍵同源問題要另寫一條限制。
- **預期最可能的結果**：P-LLM 介於 L 與 P-human 之間；相當比例的組程式寫不出或無法執行（依 C35 的小模型結果），掉回原值。
- **為什麼仍有價值**：若 P-LLM ≥ L，「讓程式做」就不需要人寫規則，展場可以講「模型寫程式、程式填值、判定器查」這條路；若 P-LLM < L，就有一個預註冊的負結果，說明 E-b 的好表現來自人寫規則，展場不應宣稱程式路線通用。
- **成本**：GPU 只用於生成候選程式，每組 k 次短生成，遠少於正式批任何一臂的修復輪（不抓頁）；人力約 1–2 人日寫預註冊與凍結、0.5 人日跑分析。

### 實驗二：拆開「定位」「片段內容」「多一輪」——oracle 定位臂＋安慰劑片段臂

- **要回答的問題**：L 對 S 的增益裡，多少來自「選對行」、多少來自「附上的頁面片段」、多少只是「多送回幾行、多一輪」？判定器若完美，最多還能多多少？
- **為什麼文獻還沒回答**：C08（隨機位置）、C25（同 token 填充）、C13 與 PR#120 REFLECT（安慰劑）分別在推理與程式任務做過其中一兩項，沒有在表格擷取、判定器不看答案、有行鎖的設定下同場拆三項。
- **資料與對照**：重用凍結教材與 c0；新增兩臂：O（用答案鍵標真正錯的行，**只作上限描述、不進主判定**）、P（與 L 同數同位置的行，但附**別頁**或同頁無關段落的片段）。與既有 L、R、S 同回合上限、同 token 上限。
- **預期最可能的結果**：O 只比 L 高一點（判定器對有填錯行已標 95.8%／97.4%），剩下的錯集中在 D3 巧合型；P 接近 S 或 R——片段內容是主要成分。
- **為什麼仍有價值**：若 O≈L，就有依據說「再改判定器的報酬很小」，資源該轉去實驗一；若 P≈L，則片段內容不重要、要重新解讀 L 的機制。兩種都改變下一步。
- **成本**：約等於正式批中**兩個臂**的修復輪（O、P 各一）；不重跑 c0。人力約 2 人日（預註冊、安慰劑片段的機械產生規則、分析）。

### 實驗三（可選，成本最高）：同 token 整份重抽＋判定器挑選，對局部修復

- **要回答的問題**：同樣的 token，把整份初稿重抽一次（或數次）再用判定器挑空白與可疑最少的一份，會不會比局部修復好？（C01、C05 的同預算問題）
- **為什麼文獻還沒回答**：C01 在程式生成量過、C05 在推理量過；在「agent 上網整理表格」這種每次抓頁都很貴的任務沒有。
- **資料與對照**：要重跑 c0 等級的 agent session（含抓頁），臂：RS（重抽＋判定器挑）vs L，token 對齊到 L 的實際用量；E5 成本腿的口徑要先修好（cache 計法一致，結論檔限制 8–9）。
- **預期最可能的結果**：L 較省且整份全對較高，因為重抽會把已對的行一起重來（C29 的過度編輯問題的極端版）。
- **為什麼仍有價值**：補上 §3.2 第 6 點的空缺，讓「局部修復划算」有對照資料而不是推論。
- **成本**：約等於再跑一次 c0 批（含抓頁），是三個實驗中最貴的；建議只在實驗一、二做完後才決定。

### 不值得做的方向

| 方向 | 理由 |
|---|---|
| 讓 LLM 自我批評找錯，取代規則判定器 | C05、C06、C07、C45 已一致顯示無外部訊號的自我批評不可靠；C09、C10 說小模型更差 |
| 把 D3 換成 NLI 或 LLM 判定器當主線 | PR#120 已列多篇（ProvenanceGuard、VeriTrail、RAC）；我們的判定器對有填錯行已標 95.8%／97.4%，換掉的空間小、還要呼叫模型 |
| 用 RL 訓練小模型自我修正（SCoRe／CoCoS 類） | C10、C11 需要 RL 訓練基建；不符合「判定不用模型」的設計，展場也看不出差別 |
| 做通用網頁擷取的 SOTA（SWDE） | C38、C35、C39 已在做；我們只有一個任務族，比不出意義 |
| 用同教材、同模型再跑第三批複製 | 兩批都已 `pass`，第三批的新資訊很少；同樣的 GPU 用在實驗一或二較值得 |
| 保留度微調或保留指令（C29、C30） | 我們用程式行鎖，兩批還原失誤都是 0，保留度在本設計中已由程式確定 |

## 5. 不確定與沒查到的事

1. **會議出處**：表中標「依常見引用／未核」或「未核」的 17 篇（C02、C03、C04、C07、C11、C12、C14、C15、C18、C20、C26、C28、C36、C37、C40、C43、C46）只有 arXiv 頁，會議名是我的記憶或作者未註記，本次沒有任何頁面核到。OpenReview 與 ACM DL 當天無法開啟。
2. **只讀摘要的 16 篇**（C03、C07、C14、C15、C18、C24、C27、C28、C31、C32、C40、C41、C42、C43、C44、C46）：結論只到摘要層級；C24 的 15–17× 與 C07 的「批評內容影響小」都只來自摘要。
3. **沒查到**：≤10B 模型寫網頁或表格解析程式的直接研究；表格擷取任務中「隨機挑行」對照的先例；「修後人要開幾份」的人工複核負擔量測。arXiv API 多次回 429，搜尋不完整；ACM DL、IEEE Xplore 沒有搜尋。
4. **經典 wrapper induction 文獻**（Kushmerick 1997 等）與 FlashExtract 類以例子合成擷取程式的工作沒有開到原文，本文**不引用**；它們可能早已處理「站點專用程式 vs 通用方法」的取捨。
5. **數字未核的地方**：C08 隨機位置基線的具體數值在表格內、未引用；C35 只引用能對上列名的主表列；C25 的「+6.3～+13.7pp」是我以 SWE-bench Lite 300 題自己換算。
6. **我們自己的數字**：L−R 的「+10.9pp／+16.3pp」是我用結論檔整份全對計數換算，不是預註冊的固定句；§4 的 GPU 成本未查正式批紀錄。
7. **C13** 是單一作者、54 頁的預註冊報告，設計細節很多，我只讀了摘要、設計總表與外部效度段，可能誤解其臂的定義。
8. **C23–C25、C29、C30、C33、C38** 都是 2026 年的預印本（C29 自述 EMNLP 2026 接受），尚無同儕審查的正式版可對照。
