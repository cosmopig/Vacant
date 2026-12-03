# 題目 A：出處／歸因驗證與表格、數值事實查核——「不看答案的判定器」還剩什麼可做（2026-11-30）

**這份文件只整理文獻與既有結果，沒有呼叫任何模型、沒有重跑或改寫任何凍結結果。**
逐篇查證欄位在同名 JSON（`GAP_A_ATTRIBUTION_VERIFICATION_20261130.json`）；第 2 節的表格與 JSON 由同一份資料產生，內容一致。

查證方式與界線：

- 查閱日期一律 2026-11-30。共列 44 篇：42 篇讀到原文，2 篇查不到原文（只列名，不計入結論）。
- 讀到的 42 篇裡，2024–2026 年有 18 篇，綜述 5 篇。
- 「原文部分章節」指：下載原文 PDF，讀摘要、引言、結論、限制節，並用關鍵字定位方法與實驗段落。**不是逐頁通讀**；沒讀到的段落裡若有反例，本文不會知道。
- 標「arXiv 預印本」者，表示在所讀原文中查不到同儕審查出處；不代表確定沒有正式版本。
- 所有數字只取自所讀原文；原文沒寫或沒讀到的欄位寫「所讀章節未記錄」或「查不到」。
- 已由 PR #120 文件（`docs/research/LIT_EVIDENCE_GUIDED_REPAIR_20261130.md`，分支 `research/lit-evidence-guided-repair`）查過的 RARR、Self-Refine、CRITIC 等修復類文獻，本文不重查，只在需要處引用該文件。

本實驗線的既有數字（只引用，不重算）：

| 項目 | 正式批（78 組） | 複製批（80 組） | 出處 |
|---|---|---|---|
| L−S 整份全對差（95% 區間） | +0.359（0.244–0.474） | +0.4875（0.35–0.6375） | 兩份 CONCLUSION 檔 |
| c0 初稿：判定器標到的錯行 | 460/480 = 0.958 | 714/733 = 0.974 | 兩份 REVIEW_LOAD 檔 |
| c0 初稿：沒被標、直接收下的錯行 | 20/1982 = 0.010 | 19/1966 = 0.010 | 同上 |
| c0 初稿：人要看的行比例 | 480/2462 = 0.195 | 714/2680 = 0.266 | 同上 |
| c0 初稿：人要打開的整份報告 | 66/156 = 0.423 | 76/160 = 0.475 | 同上 |
| L 臂修完後：沒被標、直接收下的錯行 | 20/2426 | 19/2540 | 同上 |
| 專用解析程式：填出行的正確率 | 2705/2705 | 2838/2838 | 兩份 posthoc_deterministic_extract |
| 專用解析程式：整份全對 | 142/156 | 156/160 | 同上 |

漏網錯行在修復前後數目相同（20→20、19→19），這就是「判定器漏掉的錯在修復後仍在」的數字來源。
註：複製批的 REVIEW_LOAD 檔標題寫成「正式批」，內容數字是複製批的；本文照內容引用，沒有改那份檔。

---

## 1. 一頁結論

**直說：D3「值字串在不在 agent 抓過的頁面」不是新方法，是已知基線的一個變體；「判定→局部改寫」也已是既有技術類別。** 剩下的空間是**量測型**的，不是方法型的。

**已經被做到的程度**

| 我們的做法 | 文獻中已有的同類 | 已量過什麼 |
|---|---|---|
| D3：值字串是否出現在來源 | QUIP-Score（EACL 2024）對語料做字元 n-gram 比對；PARENT（ACL 2019）以字面重疊把 n-gram 對齊到表格；金融數值幻覺研究（arXiv 2026）第三層用字面比對來源 | 三篇作者都把字面比對定位為**下界**：會漏語意支持、也會被巧合命中騙過 |
| 把比對縮到「對應列」 | Wiseman 2017 的 RG：抽（實體, 值, 類型）到資料記錄比對；2021 INLG 準確度共享任務中 Laval 隊「在來源資料上做列—欄查找」抓 Name／Number 錯 | Thomson & Reiter 指出 RG 只能抓 Name 與 Number 錯，對這兩類 recall 不到 40%；Laval 是「自動預標＋一位人工」混合，有對人工金標的 precision／recall |
| 「值存在但放錯位置」的錯 | intrinsic hallucination（Maynez 2020）；EntE，含施受者互換（FRANK 2021）；Context error 與 Incorrect named entity（Thomson & Reiter 2020）；contradictory（AttrScore 2023） | 都有人工標註協定與計數；Thomson & Reiter 的 Context error 例子正是「分數對、球隊錯」 |
| 格／列層級歸因 | FEVEROUS（格子證據含標頭）、ToTTo（標記格子）、MATSA（2024）、TraceBack（2026）、ViTaB-A（2026）、RSAT（2026） | ViTaB-A：答案準確度遠高於列欄歸因準確度，JSON 接近隨機；判定多靠 LLM 或 NLI |
| D2：格式／樣式檢查 | Lerman, Minton, Knoblock 2003 wrapper verification：學欄位資料樣式來驗 wrapper | 27 個 wrapper、一年、37 次變更抓到 35 次，precision 0.73、recall 0.95 |
| 判定後只改被標的部分 | FinGround（2026）原子主張分類→分路驗證→只改不支持的主張；RAG 歸因綜述（2026）把「生成後修正」列為一類 | FinGround 報告改寫每條主張有 4.1% 機率引入新錯 |
| 不用大模型的判定 | MiniCheck（EMNLP 2024）770M 達到接近 GPT-4 的準確度、成本約 1/400；SummaC、AlignScore、FactCC | 全在自由文字的句子支持上量，不是表格格值 |
| 讓程式擷取而不是讓模型填值 | AutoScraper（2024）讓 LLM 產生 XPath 式 scraper | executability；作者說只限垂直網頁 |

**還沒人做或沒做好的（就所讀範圍）**

1. **「全頁字串比對」與「限定對應列比對」在同一批輸出上的直接消融。** RG 與 Laval 都做了列層級比對，但沒有與全頁字串基線並排量 recall、誤標與人要看的量；QUIP 等只做全域字面比對。沒有找到兩者在 agent 填表任務上的比較。
2. **判定器漏網錯在「閘門＋局部修復」之後的去向，有隨機同數挑行的對照。** 文獻報的多是偵測 F1 或修完後的整體分數。FinGround 量了改寫引入的新錯，但沒有隨機挑行對照；沒有看到有人把漏網錯按錯誤類型拆開，追到修復後。
3. **「值在頁面」不等於「值是從那裡讀來的」，在 agent 執行紀錄上檢查。** Correctness is not Faithfulness（2024）用介入法量到事後合理化可達 57%，但對象是 RAG 引用，不是 agent 的抓取步驟。
4. **不用模型的判定和 ≤1B 小模型判定在表格行上的正面比較。** MiniCheck 等沒有在格值層級量過；格層級歸因工作用的是 LLM。

**以我們的條件真的做得到的**

- 第 1 項：**做得到，而且幾乎不用 GPU。** 已有兩批 c0 初稿、答案鍵、執行紀錄，以及含列定位規則的專用解析程式（RULES_v1）。只要把解析程式的列定位拿來「只判不填」，就能在既有輸出上重判。
- 第 2 項：**做得到。** 我們已有預註冊對照與隨機同數臂，缺的只是把漏網錯行按錯誤類型拆開（共 39 行，人工可負擔）。
- 第 3 項：**部分做得到。** 執行紀錄可以追到值第一次出現在哪一步抓回的頁面。但要做介入（改頁面看 agent 是否跟著改）就要重跑模型，屬於新實驗。
- 第 4 項：**條件上做得到**（MiniCheck-FT5 為 770M，可本機），但需要呼叫模型，必須另外核准；而且預期增益小（見第 4 節實驗三）。

**不該說的話：** 以上「沒找到」都只對本次讀到的 42 篇成立。結果來自單一足球表格任務族、單一本機模型，不能寫成通用的判定器效果。

---

## 2. 分類文獻表

類別：A 歸因／引用驗證；B 不用 LLM 或小模型判定；C 錯誤分類與量法；D 表格與數值查核；E 表格轉文字與格列歸因；F 網頁擷取結構化驗證；G 綜述。
完整欄位（閱讀章節、任務與指標、模型、成本／人力數字）見 JSON。

| 編號 | 類別 | 文獻 | 出處 | 閱讀狀態 | 訊號 | 判定者 | ≤10B 本機 | 主要結論 | 作者自述限制 | 與我們的關係 |
|---|---|---|---|---|---|---|---|---|---|---|
| ais | A 歸因／引用驗證 | [Measuring Attribution in Natural Language Generation Models](https://aclanthology.org/2023.cl-4.2.pdf) | Rashkin et al.，Computational Linguistics 49(4) | 原文部分章節 | 人依兩階段問卷判斷：先判可解讀性，再判是否可歸因於來源 P | 人 | 不適用（判定者是人） | AIS 可用人工以中高一致度標註；在 ToTTo 上把表格當來源 P 套用 | 作者指出參考答案本身也常不可歸因（例如 CNN/DM 參考摘要 AIS 僅 54.1），用參考答案當金標有問題 | 「可歸因」的人工定義基準；我們的 D3 是 AIS 的極弱自動近似（只看字串，不看語意與位置） |
| alce | A 歸因／引用驗證 | [Enabling Large Language Models to Generate Text with Citations (ALCE)](https://aclanthology.org/2023.emnlp-main.398.pdf) | Gao et al.，EMNLP 2023 | 原文部分章節 | 引用文件與句子之間的 NLI 蘊含（TRUE，T5-11B） | NLI | 否（判定器 11B） | ELI5 上最佳模型約一半時間缺完整引用支持 | 作者承認 NLI 無法判斷部分支持，使 precision 比人工判定偏低；引用品質受 NLI 準確度限制 | 最常被引用的自動引用驗證基線；它驗的是「句子被文件支持」，不是「值落在正確列」 |
| attributedqa | A 歸因／引用驗證 | [Attributed Question Answering: Evaluation and Modeling for Attributed Large Language Models](https://arxiv.org/abs/2212.08037) | Bohnet et al.，arXiv 預印本 | 原文部分章節 | AutoAIS：NLI 判定答案是否可歸因於所附段落；人工 AIS 為金標 | NLI＋人 | 判定器規模所讀章節未記錄；生成端否 | retrieve-then-read 架構最佳；事後補歸因較難；AutoAIS 在系統層級與人工相關佳 | 作者把人工評分當金標，AutoAIS 只適合當開發指標或帶雜訊的訓練訊號 | 「事後補出處」比「先檢索再寫」難，與我們退回重寫的設計相關 |
| attrscore | A 歸因／引用驗證 | [Automatic Evaluation of Attribution by Large Language Models (AttrScore)](https://aclanthology.org/2023.findings-emnlp.307.pdf) | Yue et al.，Findings of EMNLP 2023 | 原文部分章節 | LLM 提示或微調小模型做三分類：attributable／extrapolatory／contradictory | LLM（含微調小模型） | 是（有開放的較小模型；具體規模所讀章節未記錄） | GPT-4 在 AttrEval-GenSearch 約 85%；小模型以改造 QA／NLI／事實查核資料微調可接近 | 作者承認 GPT-4 同時是被測系統（New Bing）與判定者可能偏差；模擬錯誤比真實錯誤簡單 | extrapolatory 對應「來源沒有」，contradictory 對應「來源有但對不上」；不含錯列這種結構錯 |
| verifiability | A 歸因／引用驗證 | [Evaluating Verifiability in Generative Search Engines](https://aclanthology.org/2023.findings-emnlp.467.pdf) | Liu, Zhang, Liang，Findings of EMNLP 2023 | 原文部分章節 | 人工判斷句子是否被引用完整支持 | 人 | 不適用 | 平均僅 51.5% 句子被完整支持、74.5% 引用支持對應句子 | 作者說明 verifiability 不等於事實正確；只做句子層級 | 人工審查負擔的量法可對照：我們量的是行層級「要看的比例」 |
| attributionbench | A 歸因／引用驗證 | [AttributionBench: How Hard is Automatic Attribution Evaluation?](https://aclanthology.org/2024.findings-acl.886.pdf) | Li, Yue, Liao, Sun，Findings of ACL 2024 | 原文部分章節 | 微調或零樣本模型判定主張是否被證據支持（二分類） | LLM＋NLI 模型 | 查不到 | 即使微調 GPT-3.5，macro-F1 約 80% | 作者分析 300 多個錯例：失敗主要來自細微資訊與模型／標註者資訊落差 | 自動歸因判定在語意層仍不準；支持我們不用模型、只做可查核的窄判定，但也代表窄判定會漏語意錯 |
| corrnotfaith | A 歸因／引用驗證 | [Correctness is not Faithfulness in RAG Attributions](https://arxiv.org/abs/2412.18004) | Wallat, Heuss, de Rijke, Anand，arXiv 預印本 | 原文部分章節 | 在無關文件插入短文字，觀察引用是否跟著改（介入式測試） | 規則化介入＋自動比對 | 否 | 引用正確不代表模型真的依據該文件；事後合理化可達 57% | 作者承認實證分析有限，需更多研究 | 直接質疑 D3：值出現在已抓頁面，不代表 agent 是從那裡讀來的 |
| quip | B 不用 LLM 或小模型判定 | ["According to ...": Prompting Language Models Improves Quoting from Pre-Training Data (QUIP-Score)](https://aclanthology.org/2024.eacl-long.140.pdf) | Weller et al.，EACL 2024 | 原文部分章節 | 生成文字的字元 n-gram 是否出現在語料（Data Portrait／Bloom filter） | 規則 | 不適用（判定不用模型） | 提示「根據某來源」可提高逐字引用比例 | 作者明說只計精確字面比對，會漏語意支持，是 grounding 的下界，且依賴特定語料 portrait | 與 D3 最接近的已知基線：「字串在不在來源」。差別是 QUIP 對整個語料、D3 對 agent 自己抓的頁面 |
| minicheck | B 不用 LLM 或小模型判定 | [MiniCheck: Efficient Fact-Checking of LLMs on Grounding Documents](https://aclanthology.org/2024.emnlp-main.499.pdf) | Tang, Laban, Durrett，EMNLP 2024 | 原文部分章節 | 小型分類器判斷句子是否被文件支持；訓練資料由 GPT-4 合成 | 小模型（NLI 類） | 是（770M） | 770M 模型在 LLM-AggreFact 達到接近 GPT-4 的準確度 | 限制節第一項為可解釋性（Interpretation）；其餘內容未抽出 | 若要加一個小模型判定臂，這是最合理的候選；但它判的是句子支持，不是表格列定位 |
| alignscore | B 不用 LLM 或小模型判定 | [AlignScore: Evaluating Factual Consistency with a Unified Alignment Function](https://aclanthology.org/2023.acl-long.634.pdf) | Zha, Yang, Li, Hu，ACL 2023 | 原文部分章節 | 統一對齊函數：把 7 類任務 470 萬例轉成對齊訓練 | 小模型 | 查不到 | 單一對齊模型在多數資料集優於 NLI／QA 類專用指標 | 所讀限制節內容未完整抽出，查不到具體限制敘述 | 小模型判定對照臂候選之一 |
| summac | B 不用 LLM 或小模型判定 | [SummaC: Re-Visiting NLI-based Models for Inconsistency Detection in Summarization](https://aclanthology.org/2022.tacl-1.10.pdf) | Laban et al.，TACL 2022 | 原文部分章節 | 句子層級 NLI 分數矩陣（零樣本或卷積彙整） | NLI | 查不到 | SummaCConv balanced accuracy 74.4%，比最佳基線高 5 點；關鍵是 NLI 需要句子層級輸入 | 所讀章節未抽到明確限制節 | 「切成小單位再判」與我們按行判定同一思路；顆粒度不對會害 NLI |
| factcc | B 不用 LLM 或小模型判定 | [Evaluating the Factual Consistency of Abstractive Text Summarization (FactCC)](https://aclanthology.org/2020.emnlp-main.750.pdf) | Kryściński et al.，EMNLP 2020 | 原文部分章節 | 以規則轉換（句子否定、代名詞替換、實體替換等）製造弱監督資料，訓練分類器並抽出支持／不一致片段 | 小模型 | 查不到 | 弱監督模型在較不抽象的摘要上有效 | 所讀章節未抽到明確限制節；結論節只說在較不抽象的摘要上有效 | 實體替換正是「值存在但放錯實體」的人造版本；可借用來做我們的注入錯誤 |
| true | B 不用 LLM 或小模型判定 | [TRUE: Re-evaluating Factual Consistency Evaluation](https://aclanthology.org/2022.naacl-main.287.pdf) | Honovich et al.，NAACL 2022 | 原文部分章節 | 比較 n-gram、NLI、QG-QA、嵌入等指標 | 規則＋NLI＋QA 模型 | 部分 | 大規模 NLI 與 QG-QA 表現最好且互補；n-gram 類指標較弱 | 所讀章節未抽到明確限制節 | n-gram 類（D3 所屬）在一般事實一致性上已知較弱；但這些資料集是自由文字，不是表格值 |
| maynez | C 錯誤分類與量法 | [On Faithfulness and Factuality in Abstractive Summarization](https://aclanthology.org/2020.acl-main.173.pdf) | Maynez et al.，ACL 2020 | 原文部分章節 | 人工標註幻覺片段；比較 ROUGE、BERTScore、QA、蘊含 | 人＋NLI | 不適用 | 提出 intrinsic（扭曲輸入中的資訊）與 extrinsic（加入輸入推不出的資訊）幻覺；蘊含類指標比 ROUGE 更貼近人工 | 所讀章節未抽到明確限制節 | 「值存在但放錯位置」屬 intrinsic；D3 只能抓 extrinsic |
| frank | C 錯誤分類與量法 | [Understanding Factuality in Abstractive Summarization with FRANK](https://aclanthology.org/2021.naacl-main.383.pdf) | Pagnoni, Balachandran, Tsvetkov，NAACL 2021 | 原文部分章節 | 人工依細分類標註錯誤；用來評估各自動指標 | 人 | 不適用 | 錯誤分 PredE、EntE（關係存在但主要論元錯，含施受者互換）、CircE（時間地點等情境）、CorefE、LinkE、OutE（來源沒有）、GramE | 所讀章節未抽到明確限制節 | 錯列／錯實體在 FRANK 的名稱是 EntE；D3 對 EntE 結構上看不到 |
| thomson2020 | C 錯誤分類與量法 | [A Gold Standard Methodology for Evaluating Accuracy in Data-To-Text Systems](https://aclanthology.org/2020.inlg-1.22.pdf) | Thomson, Reiter，INLG 2020 | 原文部分章節 | 人工（3 位標註者）對照比賽資料逐詞標錯 | 人 | 不適用 | 錯誤類型：Incorrect number、Incorrect named entity、Incorrect word、Context error、Not checkable、Other | 所讀章節未抽到明確限制節 | Context error 例：球員分數對、但球隊錯——這正是我們「值在來源、位置錯」的同義詞 |
| tr2021 | C 錯誤分類與量法 | [Generation Challenges: Results of the Accuracy Evaluation Shared Task](https://aclanthology.org/2021.inlg-1.23.pdf) | Thomson, Reiter，INLG 2021 | 原文部分章節 | 參賽法：規則＋分類器（Laval：在來源資料上做列—欄查找）、規則 NLG 事實＋語意相似（Charles-UPF）等 | 規則＋小模型＋人（混合） | 是 | 自動方法對需計算或推論的語意錯誤仍困難；Wiseman 的 RG 指標只能抓 Name 與 Number 錯，且對這兩類 recall 不到 40% | 作者說明參賽隊伍少（4 隊）、只有籃球一個領域；Context error 共 51 個，其中 50 個與球員所屬球隊有關 | 「在來源資料上做列—欄查找」即我們想做的結構化定位，2021 年已有人做並與人工金標比較 |
| kasner2024 | C 錯誤分類與量法 | [Beyond Traditional Benchmarks: Analyzing Behaviors of Open LLMs on Data-to-Text Generation](https://aclanthology.org/2024.acl-long.651.pdf) | Kasner, Dušek，ACL 2024 | 原文部分章節 | 人工與 GPT-4 無參考指標標出錯誤片段 | 人＋LLM | 是（三個 7B） | 開放模型超過 80% 輸出至少有一個語意錯誤；人工與 GPT-4 在詞層級分類常不同，但在例子／領域層級相關（0.53／0.85） | 作者說明沒與其他 D2T 方法比較；長輸入需截短、無法做 few-shot | 與我們同屬 7B 級本機模型處理結構化資料；顯示錯誤率高且需要人工或強模型判定 |
| dusek2020 | C 錯誤分類與量法 | [Evaluating Semantic Accuracy of Data-to-Text Generation with Natural Language Inference](https://aclanthology.org/2020.inlg-1.19.pdf) | Dušek, Kasner，INLG 2020 | 原文部分章節 | 資料用簡單樣板轉成句子，雙向 NLI 判 omission／hallucination | NLI | 查不到 | 效果可與群眾標註或手寫規則腳本相比 | 作者承認資料集有限、尚未處理長文本與內容選擇 | E2E 原本就有手寫規則腳本做 slot 錯誤檢查，是「規則判定器」在 data-to-text 的前例 |
| tabfact | D 表格與數值查核 | [TabFact: A Large-scale Dataset for Table-based Fact Verification](https://arxiv.org/abs/1909.02164) | Chen et al.，ICLR 2020 | 原文部分章節 | 表格＋陳述的蘊含判定；程式（LPA）在表上執行或 Table-BERT | 小模型＋符號程式 | 是 | 建立表格事實查核基準；需符號與語言推理並用 | 所讀章節未記錄具體準確度數字與限制敘述 | 表格查核的標準資料集；任務是驗證陳述，不是驗證抽取出來的格值 |
| feverous | D 表格與數值查核 | [FEVEROUS: Fact Extraction and VERification Over Unstructured and Structured information](https://arxiv.org/abs/2106.05707) | Aly et al.，NeurIPS 2021 Datasets and Benchmarks | 原文部分章節 | 證據為句子及／或表格格子（含列欄標頭作為脈絡）；基線同時預測證據與標籤 | 小模型＋人工標註 | 查不到 | 把表格格子當成可引用的證據單位，並要求格子對 | 所讀章節未抽到量化限制 | 格子層級證據＋標頭脈絡＝「對到對應列」的資料集形式 |
| scitab | D 表格與數值查核 | [SCITAB: A Challenging Benchmark for Compositional Reasoning and Claim Verification on Scientific Tables](https://aclanthology.org/2023.emnlp-main.483.pdf) | Lu et al.，EMNLP 2023 | 原文部分章節 | 專家驗證的科學表格主張；模型直接判定 | LLM＋人工標註 | 查不到 | 除 GPT-4 外幾乎接近隨機；難點是表格定位（grounding）、主張歧義、組合推理 | 作者說明聚焦數值推理類主張 | 小模型在表格上連查核都難，支持「判定不要交給小模型」 |
| tabver | D 表格與數值查核 | [TabVer: Tabular Fact Verification with Natural Logic](https://arxiv.org/abs/2411.01093) | Aly, Vlachos，arXiv 預印本 | 原文部分章節 | LLM 產生問題，再以函數在表格上執行算術，接到確定性的自然邏輯推導 | LLM＋確定性程式 | 查不到 | 把數值與算術函數納入自然邏輯，使推導可逐步查核 | 作者承認自然邏輯推理能力小於一階邏輯；需要 LLM 解析主張 | 「判定步驟可查核」的做法；與我們不用模型的判定方向一致，但它仍用 LLM 解析 |
| quantemp | D 表格與數值查核 | [QuanTemp: A Real-world Open-domain Benchmark for Fact-checking Numerical Claims](https://arxiv.org/abs/2403.17169) | Venktesh V et al.，arXiv 預印本（v3） | 原文部分章節 | 主張分解＋數值理解 NLI | NLI＋小模型 | 是 | 現有方法在真實數值主張上表現不足；最佳基線改善最多 11.78%（摘要語） | 所讀章節未抽到限制節；正式會議出處在所讀原文中查不到 | 數值主張查核是活躍方向，但它查的是公開主張，不是 agent 填表 |
| numfc2025 | D 表格與數值查核 | [A Benchmark for Open-Domain Numerical Fact-Checking Enhanced by Claim Decomposition (QuanTemp++)](https://arxiv.org/abs/2510.22055) | Venktesh V, Prabhu, Anand，arXiv 預印本 | 原文部分章節 | 模擬人工查核者的主張分解檢索；過濾時間洩漏與裁決理由洩漏 | LLM＋自動過濾 | 查不到 | 提出 retrieval-verifier gap：檢索好壞與判定好壞分開量 | 所讀章節未見明確限制節 | 「證據洩漏」概念：我們的 D3 若頁面含答案鍵來源，需要確認不是用答案判答案 |
| finground | D 表格與數值查核 | [FinGround: Detecting and Grounding Financial Hallucinations via Atomic Claim Verification](https://arxiv.org/abs/2604.23588) | Guo, Wu, Yiu，arXiv 預印本 | 原文部分章節 | 原子主張分六類，依類型分路驗證（含以表格格值重算公式），不支持的主張改寫並附段落／格子引用 | LLM＋確定性算術＋蒸餾小模型 | 是（8B） | 通用偵測器把所有主張一視同仁，漏掉 43% 需對表格重算的計算錯；提出 retrieval-equalized 評估 | 作者承認改寫每條主張有 4.1% 機率引入新錯；新領域需 2,500–3,000 例標註；對齊 F1 87.2% 代表約 13% 錯位往下傳 | 與我們最接近的「判定→局部改寫」流程；它的 4.1% 改寫引入錯，是我們「修復會引入新錯」的外部對照 |
| numhal_fin | D 表格與數值查核 | [When Financial Fine-tuning Fails: A Three-Level Detectability Analysis of Numerical Hallucination in Domain-Adapted Language Models](https://arxiv.org/abs/2609.04806) | Li, Liu，arXiv 預印本 | 原文部分章節 | 規則：貨幣數字、慣例數字、無根據量化主張三層；第三層以字面比對來源 | 規則＋人工抽驗 | 查不到 | 領域微調後數值幻覺大幅增加（base 5.4%、FT-A 明顯幻覺 82.5%） | 作者明說第三層用字面比對而非語意蘊含，只能當保守下界，建議人工抽驗 | 2026 年仍有人用字面比對當數值判定，並且同樣承認它是下界——與 D3 定位相同 |
| totto | E 表格轉文字與格列歸因 | [ToTTo: A Controlled Table-to-Text Generation Dataset](https://aclanthology.org/2020.emnlp-main.89.pdf) | Parikh et al.，EMNLP 2020 | 原文部分章節 | 以標記格子為條件生成一句；人工檢查是否被表格支持 | 人＋自動指標（BLEU、PARENT） | 查不到 | 模型會產生表格不支持的片段 | 所讀章節未抽到限制節 | 標記格子（highlighted cells）就是「範圍縮到對應格」的資料形式 |
| parent | E 表格轉文字與格列歸因 | [Handling Divergent Reference Texts when Evaluating Table-to-Text Generation (PARENT)](https://aclanthology.org/P19-1483.pdf) | Dhingra et al.，ACL 2019 | 原文部分章節 | 生成與參考的 n-gram 是否與表格對齊（以與表格的字面重疊判定蘊含） | 規則 | 不適用 | PARENT 與人工相關優於 BLEU；並比較 Wiseman 的抽取式指標，RG-F 有效但需訓練抽取器 | 所讀章節未抽到明確限制節（本文推論：以字面重疊近似蘊含，會漏同義改寫） | 比 D3 多一步：比對對象是表格的（屬性, 值）而不是整頁字串，但仍不分列 |
| wiseman | E 表格轉文字與格列歸因 | [Challenges in Data-to-Document Generation](https://aclanthology.org/D17-1239.pdf) | Wiseman, Shieber, Rush，EMNLP 2017 | 原文部分章節 | 訓練資訊抽取模型從生成文抽（實體, 值, 類型）三元組，再到資料記錄中比對 | 小模型（IE） | 是（小型 IE 模型） | RG 檢查抽出的（實體, 值, 類型）是否在記錄中，等於綁定實體的值比對 | 後續 Thomson & Reiter 2020／2021 指出 RG 只抓 Name 與 Number 錯，recall 不到 40% | 「值＋實體一起對」這種列層級比對 2017 年就有，且已被量出 recall 偏低 |
| matsa | E 表格轉文字與格列歸因 | [MATSA: Multi-Agent Table Structure Attribution](https://aclanthology.org/2024.emnlp-demo.26.pdf) | Mathur, Siu, Lipka, Sun，EMNLP 2024 System Demonstrations | 原文部分章節 | LLM 多代理把表格實體加上結構與統計描述，再檢索對應列與欄 | LLM | 否 | 提出事後列欄層級歸因任務與系統 | 作者承認只限表格、只有英文、依賴 LLM API | 列層級歸因作為任務已被定義，但用的是 LLM，不是規則 |
| traceback | E 表格轉文字與格列歸因 | [TraceBack: Multi-Agent Decomposition for Fine-Grained Table Attribution](https://arxiv.org/abs/2602.13059) | Anvekar et al.，arXiv 預印本 | 原文部分章節 | LLM 剪裁列欄、分解問題、把答案片段對到格子；FAIRSCORE 以原子事實＋蘊含估 precision／recall | LLM＋NLI | 查不到 | 多代理格層級歸因明顯優於基線 | 作者承認只限單表；核心依賴 LLM；FAIRSCORE 低估絕對 precision；無法與 MATSA 實作比較；只有英文維基表 | 格層級歸因的最新量測；判定仍靠 LLM |
| vitaba | E 表格轉文字與格列歸因 | [ViTaB-A: Evaluating Multimodal Large Language Models on Visual Table Attribution](https://arxiv.org/abs/2602.15769) | Alqurnawi et al.，arXiv 預印本（ICLR 2026 workshop 審查中） | 原文部分章節 | 要求 mLLM 指出支持答案的列與欄 | LLM（被測）＋規則比對金標 | 查不到 | 歸因準確度遠低於 QA 準確度，JSON 輸入接近隨機；列比欄可靠 | 所讀章節未抽到限制節 | 直接量了「答對但指不出對應列」：答案正確與位置正確是兩回事 |
| rsat | E 表格轉文字與格列歸因 | [RSAT: Structured Attribution Makes Small Language Models Faithful Table Reasoners](https://arxiv.org/abs/2605.00199) | Gajjar, Subramaniakuppusamy，arXiv 預印本 | 原文部分章節 | 訓練小模型輸出格層級引用；獎勵含 NLI 忠實度、引用有效性（規則）、精簡度 | NLI＋規則 | 是 | 忠實度從 0.224 到 0.826；引用有效性 0.992；事後補歸因格式成功率低於 13% | 作者承認訓練與評估用同一 DeBERTa NLI（循環）、只測分布內、EM 0.000–0.018 | 小模型可被訓練成「邊做邊引格子」；事後補引用失敗，與我們事後退回重寫的方向相反 |
| qablueprint | E 表格轉文字與格列歸因 | [The Challenge of Achieving Attributability in Multilingual Table-to-Text Generation with Question-Answer Blueprints](https://arxiv.org/abs/2503.23204) | Haussmann，arXiv 預印本 | 原文部分章節 | 先產生 QA 藍圖再生成；以自動指標與人工評估可歸因性 | 評估方式所讀章節未記錄 | 是 | 藍圖在英文改善可歸因性，多語設定反而變差 | 作者承認資料與模型規模小，需在 ToTTo 與更大模型驗證 | 中間計畫步驟不一定有效，且隨語言而變 |
| lerman2003 | F 網頁擷取結構化驗證 | [Wrapper Maintenance: A Machine Learning Approach](https://doi.org/10.1613/jair.1145) | Lerman, Minton, Knoblock，Journal of Artificial Intelligence Research 18 | 原文部分章節 | 從正例學每個欄位的資料樣式（DataProG），以抽出資料是否符合樣式驗證 wrapper | 規則（統計樣式） | 不適用 | 37 次變更偵測到 35 次，precision 0.73、recall 0.95；另有重新歸納 wrapper | 作者承認資料收集受限、訓練集偏小；部分欄位（如 Bigbook state）p 很低 | 我們的 D2（格式不合）就是 wrapper verification 的欄位樣式檢查；這條線 2003 年已做並量過 |
| autoscraper | F 網頁擷取結構化驗證 | [AutoScraper: A Progressive Understanding Web Agent for Web Scraper Generation](https://arxiv.org/abs/2404.12753) | Huang et al.，arXiv 預印本 | 原文部分章節 | LLM 依 HTML 階層產生 XPath 式動作序列，在多頁上執行驗證 | LLM＋執行檢查 | 查不到 | 讓 LLM 產生可重用 scraper 比每次由 LLM 直接擷取更有效率 | 作者承認只限垂直網頁擷取、依賴骨幹 LLM 的 HTML 理解 | 直接支持我們「專用解析程式比模型重寫好」：讓模型寫解析器，而不是讓模型填值 |
| kushmerick2000 | F 網頁擷取結構化驗證 | [Wrapper Verification](https://doi.org/10.1023/A:1019229612909) | Kushmerick，World Wide Web 3 | 查不到 | 查不到 | 查不到 | 查不到 | 查不到 | 查不到 | wrapper 驗證的經典文獻；本次只能以 Lerman 2003 的相關工作節確認其存在 |
| robustwebx2009 | F 網頁擷取結構化驗證 | Robust Web Extraction: An Approach Based on a Probabilistic Tree-Edit Model | Dalvi 等（作者名未從原文核實），SIGMOD 2009（未從原文核實） | 查不到 | 查不到 | 查不到 | 查不到 | 查不到 | 查不到 | XPath 在頁面改版下的穩健性；本次查不到原文 |
| jisurvey | G 綜述 | [Survey of Hallucination in Natural Language Generation](https://doi.org/10.1145/3571730) | Ji et al.，ACM Computing Surveys 55(12) | 原文部分章節 | 整理各任務幻覺定義、指標與緩解 | — | — | data-to-text 節把 PARENT 等統計指標與 IE、QA、NLI 指標並列 | 綜述本身說明各任務定義不一 | 確認字面／n-gram 對齊在 data-to-text 是被歸為「統計式」的已知指標類別 |
| guo2022 | G 綜述 | [A Survey on Automated Fact-Checking](https://aclanthology.org/2022.tacl-1.11.pdf) | Guo, Schlichtkrull, Vlachos，TACL 2022 | 原文部分章節 | 框架：主張偵測、證據檢索、裁決、理由 | — | — | 證據可為表格；實務查核機構會用政府表格 | — | 查核流程框架；我們的 D3 對應「證據檢索已做完、只看值在不在」 |
| lisurvey | G 綜述 | [A Survey of Large Language Models Attribution](https://arxiv.org/abs/2311.03731) | Li et al.，arXiv 預印本 | 原文部分章節 | 歸因來源、方法與評估整理 | — | — | 歸因兩項基本要求：完整引用（高 recall）與引用準確（被來源完整支持） | 作者指出何時需要歸因、如何區分常識與需引用的知識仍不清楚 | 定義層級的參考 |
| evsurvey2025 | G 綜述 | [Attribution, Citation, and Quotation: A Survey of Evidence-based Text Generation with Large Language Models](https://arxiv.org/abs/2508.15396) | Schreieder, Schopf, Färber，arXiv 預印本 | 原文部分章節 | 整理評估指標族：人工、NLI、字面重疊、LLM-as-judge、檢索式、語意相似 | — | — | 列出各指標限制：NLI 指標需預訓練模型、假設每句一個主張、無法評估未引用的主張 | — | 字面重疊被列為獨立指標族，再次確認 D3 類判定是已知類別 |
| ragattrsurvey2026 | G 綜述 | [Attribution Techniques for Mitigating Hallucinated Information in RAG Systems: A Survey](https://arxiv.org/abs/2601.19927) | Zhao, Liu, Zheng, Lam，arXiv 預印本 | 原文部分章節 | 分類 RAG 歸因技術 T1–T4，含生成後修正 | — | — | 生成後修正（post-generation response correction）是已分類的技術族 | 作者承認缺乏完整評估與系統性比較 | 「判定後局部修正」在 RAG 綜述中已是既有類別 |

---

## 3. 對我們結果的直接質疑

### 3.1 已經有人說過同樣的事

| 我們的說法 | 誰已經說過 | 差別 |
|---|---|---|
| 字串比對判定器抓得到大部分錯、但有漏網 | QUIP-Score、PARENT、金融數值幻覺研究（2026）都把字面比對當下界；TRUE（2022）在自由文字上量到 n-gram 類指標弱於 NLI 與 QG-QA | 我們的值是短格值、比對對象是 agent 自己抓的頁，所以涵蓋率高（0.958／0.974）。這比較像任務特性，**不能當成字面比對本身很強的例子** |
| 專用解析程式比模型重寫好 | AutoScraper（2024）主張讓模型產生 scraper 而不是每次讓模型擷取；wrapper 文獻（Lerman 2003）整條線都建立在這個前提上 | 我們的解析程式是針對單一網站寫的。Lerman 2003 的重點正是網站改版時 wrapper 會壞，需要另外驗證 |
| 把比對縮到對應列才抓得到錯列 | Wiseman 2017 的 RG、2021 共享任務 Laval 隊的列—欄查找 | 他們量過列層級比對的 recall（RG 對 Name／Number 不到 40%），而且量法比我們細 |
| 判定器能減少人要看的量 | 2021 共享任務 Laval 隊就是「自動預標＋一位人工標註」；FinGround 報告蒸餾 8B 偵測器每查詢約 0.003 美元 | 讀到的文獻都沒有報「人要看的行比例」這種審查負擔數字。我們的 0.195／0.266 是單一任務族的描述性數字 |
| 判定後只改被標部分 | FinGround（2026）、RAG 歸因綜述（2026）的「生成後修正」；PR #120 文件列的 RARR 等 | 方法不新。我們多的是預註冊的隨機同數對照 |

### 3.2 和我們方向相反、或會削弱我們說法的結果

- **「值在頁面」不代表「值從那裡來」。** Correctness is not Faithfulness（2024）量到引用事後合理化可達 57%。D3 PASS 只說明值字串出現在某個抓過的頁面，不能說明 agent 依據了它。我們沒有任何數字能排除這種情形。
- **答對不代表位置對。** ViTaB-A（2026）量到答案準確度遠高於列欄歸因準確度。對應到我們：D3 沒標的行，就算值對，也可能是從錯列「巧合命中」；值錯的行若在頁面其他位置出現，D3 就看不到。這正是 20／19 行漏網錯的最可能來源，但**我們還沒拆，這是推論**。
- **事後補歸因效果差。** RSAT（2026）量到事後補歸因格式成功率低於 13%，主張歸因要在推理時同步產生。我們的修復是事後退回重寫，方向相反。我們的 L−S 差為正，所以結果沒有直接矛盾，但它提醒我們：要比較的不只是「退回 vs 不退回」，還有「一開始就要求附出處」。
- **改寫會引入新錯。** FinGround 量到每條改寫主張 4.1% 引入新錯。我們把未標行鎖住，避開了這個問題，但被標行重寫後是否引入新錯，在我們的結論檔裡沒有單獨拆出來（本文沒查到這個數字）。
- **小模型在表格上判定接近隨機。** SCITAB（2023）報告除 GPT-4 外的模型接近隨機；Kasner & Dušek（2024）報告三個 7B 模型超過 80% 輸出有語意錯。這支持「判定不交給小模型」，也代表如果把 D3 換成小模型判定，不應預期有大幅增益。
- **字面比對的分母問題。** 如果答案鍵來源本身就在 agent 抓過的頁面裡，D3 等於部分在用答案源判答案。QuanTemp++（2025）把這種情形稱為 justification leakage，並主動過濾。我們的判定器設計是不看答案鍵，但頁池與答案鍵來源是否重疊，本文沒有查證。

### 3.3 D3 的特別回答

- **是不是已知基線：是。** 「生成內容的字串／n-gram 是否出現在來源」是 QUIP-Score、PARENT 的核心；綜述（Ji et al. 2023 的 data-to-text 指標節、Schreieder et al. 2025 的指標分類）把它列為「統計式／字面重疊」指標族。D3 的差別只在比對對象是 agent 自己抓過的頁面，這是 agent 設定帶來的變體，不是新指標。
- **已知失效模式**（括號內為文獻名稱）：
  1. 值出現在頁面但屬於別的列或實體（intrinsic；EntE；Context error；Incorrect named entity）——D3 會放行；
  2. 值根本不在頁面但其實正確，例如換單位、四捨五入、需計算（金融數值研究的 covert 類；FinGround 的 computational errors；TabVer 處理的算術）——D3 會誤標；
  3. 同義或格式改寫（QUIP、PARENT 的作者限制）——D3 會誤標；
  4. 抓到的頁面本身就錯或是別的實體的頁（Context error 的一種）——D3 會放行；
  5. 值在頁面但模型其實沒用它（citation faithfulness）——D3 看不出來；
  6. 短數字巧合命中，例如「0」「1」「2」——字面比對共通的弱點；所讀文獻沒有專門量這一項的數字（**查不到**）。
- **縮到對應列有沒有人做過、量過：做過，也量過，但量法和我們不同。**
  - Wiseman 2017 的 RG 以 IE 模型抽出（實體, 值, 類型）再到記錄中比對；
  - Thomson & Reiter 2021 報告 RG 對 Name／Number recall 不到 40%；
  - 同一共享任務的 Laval 隊用「在來源資料上做列—欄查找」抓 Name／Number 錯，再加人工；
  - FEVEROUS、ToTTo、TraceBack、ViTaB-A 把證據單位定在格子或列欄，並量歸因準確度。
  - **沒找到的**：在同一批輸出上把「全頁字串比對」和「列限定比對」並排比，量漏網、誤標與人工負擔的變化。這就是下面實驗一。

---

## 4. 下一步實驗（最多三個）

### 實驗一：判定範圍消融（全頁 vs 對應列 vs 對應格）——事後重判，不重跑模型

- **問題**：把 D3 的比對範圍從「agent 抓過的全部頁面」縮到「頁面中對應實體的那一列」、再縮到「對應列的對應欄」，漏網錯行（20／19）會少多少？正確行誤標（正式批 20 行）會多多少？列定位失敗時會多出多少「無法判定」？
- **為什麼文獻沒回答**：RG 與 Laval 只量了列層級方法本身，沒有與全頁字串基線並排；QUIP 等只有全域比對。格層級歸因工作的判定者是 LLM。
- **資料與對照**：兩批既有 c0 初稿、L 臂最終報告、執行紀錄中的抓取頁、答案鍵（只用於事後評分，不進判定器）。列定位沿用 RULES_v1 的列對應與同名列序數規則，但只判不填。對照：現行 D3、同數隨機標行。漏網錯行由人工按錯誤類型標註：來源沒有、錯列、錯實體頁、格式差異、其他。
- **最可能的結果**：列限定會抓回一部分錯列型漏網錯，但漏網總數只會小幅下降（兩批合計 39 行，上限很低）；同時「列定位不到」的行會上升，人要看的量可能反而變多。
- **為什麼仍有價值**：它直接回答「D3 的上限是範圍造成的，還是任務本身造成的」。如果幾乎沒差，就可以停止在判定器範圍上投資，轉回解析程式路線；如果有差，就有一個在 agent 填表上量過的結構化定位數字。
- **注意**：資料已經被看過，所以只能算事後分析，必須照實標示；要變成確認性結果，判準要在看新批之前寫死，再用新的一批驗證。
- **成本**：GPU 0（判定不用模型，只跑 CPU 重判）。人力約 2–3 人日：寫列限定判定與判準約 1 日；人工標 39 行漏網錯與抽樣誤標行約 0.5 日；報告約 1 日。

### 實驗二：預註冊新批「列限定判定＋局部修復」vs「現行 D3＋局部修復」vs「解析程式直接填」

- **問題**：在新的、預註冊的一批上，換成列限定判定是否改變 L−S 的整份全對差與人要看的量？當專用解析程式可用時，「判定＋模型重寫」還剩什麼角色（例如只處理解析程式填不出的行）？
- **為什麼文獻沒回答**：FinGround 做了判定→局部改寫，但沒有隨機同數對照，也沒有與確定性擷取臂比較；AutoScraper 比的是 scraper 生成，不是閘門。
- **資料與對照**：與複製批同規模（80 組）的新任務組，最好換一個不同的網站或表格家族，以避免解析程式只對單一版面有效。臂：S（只退空白）、R（同數隨機）、L-D3（現行）、L-ROW（列限定）、P（解析程式直接填；填不出的行才交給模型）。預註冊主要比較與 Holm 校正照既有格式。
- **最可能的結果**：P 臂整份全對最高（與兩批事後結果同方向）；L-ROW 與 L-D3 差距很小。換到新網站時，解析程式的填出率會下降，這時判定器的價值才會出現。
- **為什麼仍有價值**：它把「解析程式比較好」從事後觀察變成預註冊結果，並量出解析程式在新版面上失效時判定器能補多少。這比再多一個 D3 變體更能決定下一步要做什麼。
- **成本**：需要重跑本機模型。GPU 時數以複製批實際紀錄為準；本文沒有查到那份紀錄裡的 GPU 時數，所以**不估數字**。臂數比複製批多，模型呼叫約為複製批的 1.5–2 倍（P 臂只對填不出的行呼叫模型）。人力約 4–6 人日：新網站的解析程式與答案鍵 2–3 日、預註冊 1 日、分析 1–2 日。

### 實驗三：不用模型的判定 vs 770M 小模型判定，在同一批表格行上只判不修

- **問題**：在表格格值上，MiniCheck-FT5（770M）這類小模型判定，相比 D3 或列限定判定，能多抓到多少漏網錯？要付出多少誤標？
- **為什麼文獻沒回答**：MiniCheck、AlignScore、SummaC 都在自由文字的句子支持上量；格層級歸因工作（MATSA、TraceBack、ViTaB-A）用 LLM；沒找到小模型 NLI 在 agent 填表行上的量測。
- **資料與對照**：實驗一的同一批行；把每行轉成「實體＋欄名＝值」的短句，證據用列限定後的頁面片段。對照：D3、列限定判定、兩者聯集。
- **最可能的結果**：增益很小。格值錯誤多是數字或實體對錯，字面與列定位已能處理大部分；小模型在數字比較上弱（SCITAB、Kasner & Dušek 2024 的方向）。
- **為什麼仍有價值**：可以用數字回答「要不要加模型判定」，而不是靠印象。如果增益小，就可以有根據地維持「判定器不用模型」的設計，對展場口徑也比較好說明。
- **成本**：需要呼叫模型，**必須另外核准**，與本次「不呼叫模型」的範圍不同。770M 模型只做推論，GPU 需求小；行數約 5 千行（兩批 c0 已填可判行 2462＋2680），但本文沒有實測，**不給 GPU 時數**。人力約 2 人日。

### 不值得做的方向

| 方向 | 理由 |
|---|---|
| 把 D3 包裝成新指標或取新名字 | QUIP-Score、PARENT、RG 已涵蓋；文獻都已把字面比對定為下界 |
| 用 LLM 做格／列層級歸因判定器 | MATSA、TraceBack、ViTaB-A 已在做，而且違反「判定器不用模型」的設計前提 |
| 在一般文字上再比一次 NLI 判定 vs LLM 判定 | TRUE、AttrScore、AttributionBench、MiniCheck 已經大量比較過 |
| 在已有專用解析程式的網站上繼續最佳化「模型重寫被標行」 | 兩批事後結果都是解析程式較好（2705/2705、2838/2838 填出即對）；再跑同設計只會重複 |
| 訓練小模型邊推理邊附格子引用（RSAT 路線） | 需要訓練（SFT＋GRPO），作者自承有評估循環問題；與「不用模型判定」的條件衝突 |
| 對外報一個通用的「人工負擔降多少」數字 | 只有單一足球表格任務族；讀到的文獻也沒有可比的審查負擔數字，無從對照 |

---

## 5. 不確定與查不到的事

- **查不到原文**：Kushmerick「Wrapper Verification」（World Wide Web 2000；出版社頁被驗證挑戰擋住，OpenAlex 無摘要）；「Robust Web Extraction: An Approach Based on a Probabilistic Tree-Edit Model」（SIGMOD 2009；ACM DL 回 403，Crossref 未命中，作者與出處未從原文核實）。
- **出處未核實**：QuanTemp、AutoScraper、TabVer、TraceBack、RSAT、FinGround、金融數值幻覺研究、QuanTemp++、QA blueprint、兩篇 2025／2026 綜述，在所讀原文中只看到 arXiv 版本。ViTaB-A 原文標「ICLR 2026 workshop 審查中」。
- **欄位缺口**：多篇的模型規模、成本與人力數字在所讀章節裡沒有記錄，JSON 裡照實寫「所讀章節未記錄」或「查不到」；AlignScore、SummaC、FRANK、Thomson & Reiter 2020 等的明確限制節沒有抽出。
- **未逐頁通讀**：所有「原文部分章節」都不是全文通讀；附錄裡的反例或補充數字可能漏看。
- **沒開原文、只在別的文章中看到名字的**：FActScore、SAFE（FinGround 引用）、RotoWire 之外的 data-to-text 準確度評估、E2E 的規則 slot 檢查腳本原始出處。本文沒有引用它們的任何數字。
- **我們自己的資料沒拆的**：20／19 行漏網錯的錯誤類型；被標行重寫後是否引入新錯；頁池與答案鍵來源是否重疊；兩批的 GPU 時數。這幾項在 repo 現有結論與事後分析中查不到，本文只當成實驗一、二要補的量。
- **「沒找到」的範圍**：第 1 節列的缺口只對本次讀到的 42 篇成立。中文、日文文獻與產業技術報告沒有查。
