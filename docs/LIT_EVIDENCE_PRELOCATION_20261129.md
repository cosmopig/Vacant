# 文獻調查：框架替小模型找好證據片段（2022–2026）

查閱日期：2026-11-29。範圍是「由框架先檢索、定位或切好證據片段」相對於「模型自行瀏覽與擷取」的效果、位置核對、引用生成、長輸出截斷，以及模型路由。本文只引用我實際打開讀過的來源；沒有讀到全文的項目在表中註明。所有 arXiv 版本若未查到正式發表處，一律標為預印本。

## 1. 一頁摘要

| 問題 | 一句結論 | 把握 |
|---|---|---|
| A. 先檢索／先切片段再填寫 vs. agent 自行瀏覽 | 對長 HTML、長表格與低能力模型，先做結構感知、保留行列關係的檢索或裁切，通常比整頁輸入或簡單截斷更省 token，也常維持或提高成功率；但「10B 以下模型、框架定位片段 vs. 模型自行瀏覽」的直接配對實驗很少，且小模型即使拿到正確片段仍可能不會用。 | 中 |
| B. 用列／欄／儲存格位置核對錯誤 | 位置與引用核對能抓到真實的錯列、錯欄、漏列錯誤；4B critic 在 3,600 個平衡片段上達 78.16% F1，且用於重採樣時多數設定提高最終準確率。但只給錯誤位置不等於會修正，且子字串或位置比對無法涵蓋同義改寫、聚合、單位換算與缺漏。 | 中 |
| C. 要求附證據位置或引用是否讓答案變準 | 引用主要增加可查核性；它本身不必然提高答案正確率。細粒度引用會增加格式與語義負擔，小模型的 post-hoc 引用尤其脆弱；把選證據放在生成之前、或用訓練過的結構化輸出，效果比事後要求引用好。 | 高 |
| D. 工具輸出截斷與處理 | 末端截斷會造成不可逆的資訊缺損；長上下文中相關資訊位置本來就會影響表現。較好的方向是分頁、外部保存完整輸出、可逆壓縮、保留原始關鍵 token、以及結構感知裁切；單純摘要或激進壓縮可能降低成功率，甚至增加延遲與成本。 | 高 |
| E. 反面證據 | 有多類反面證據：強模型在充足長上下文下可贏過 RAG；檢索片段可能分散小模型注意力；即使 oracle 片段，小模型利用率仍低；細到句子級的引用反而降低 attribution F1；觀察裁切若破壞結構會掉分。 | 高 |
| F. 小模型與大模型路由／級聯 | 路由與級聯能否省成本，關鍵是品質估計器；估計很差時收益大幅縮小。這是系統最佳化，不應取代先把證據定位與核對做好。 | 中 |

## 2. 逐題文獻整理

### A. 長 HTML／長表格：先檢索或先切片段再填寫

| 文獻 | 模型與大小 | 任務與資料集 | 主要數字 | 與我們情境的差異 | 閱讀範圍 |
|---|---|---|---|---|---|
| Xu et al., 2024, ICLR, [Retrieval meets Long Context Large Language Models](https://proceedings.iclr.cc/paper_files/paper/2024/hash/d75f29006df67df084e6586f1cb8458c-Abstract-Conference.html) | GPT-43B、Llama2-70B | 9 個長上下文任務 | 4K + retrieval 接近 16K：GPT-43B 平均 29.32 vs. 29.45；Llama2-70B 36.02 vs. 36.78。Llama2-70B-4K 加 retrieval 從 31.61 到 35.73。 | 模型遠大於 10B；任務是 QA／摘要／few-shot，不是 HTML 表格填寫。 | 全文 |
| Li et al., 2024, EMNLP Industry, [RAG or Long-Context LLMs?](https://aclanthology.org/2024.emnlp-industry.66/) | Gemini-1.5-Pro、GPT-4O、GPT-3.5-Turbo（大小未公開） | LongBench 與 InfiniteBench 中 9 個查詢型資料集 | LC 平均比 RAG 高 7.6（Gemini）、13.1（GPT-4O）、3.6（GPT-3.5）分；但 GPT-3.5 在平均 147k words 的兩個長資料集上 RAG 反而較好。Self-Route 用 61% token 達 GPT-4O LC 46.83 vs. 47.04。 | 強模型與長上下文 API；顯示「先切片段」不是 universally better，而是成本與上下文限制下的選擇。 | 全文 |
| Chen et al., 2024, NeurIPS, [TableRAG](https://proceedings.neurips.cc/paper_files/paper/2024/file/88dd7aa6979e352fda7c4952ca8eac59-Paper-Conference.pdf) | GPT-3.5-Turbo、Gemini-1.0-Pro、Mistral-Nemo（12B） | 大型 TableQA：ArcadeQA、BirdQA、Synthetic TabFact | ArcadeQA/BirdQA 精確匹配：TableRAG 對 ReadTable 在 GPT-3.5 為 49.2/45.5 vs. 4.6/9.1；在 Mistral-Nemo 為 46.2/45.1 vs. 5.4/8.4。合成 TabFact 放大到 1000×1000 時 TableRAG 從 83.1 降至 68.4，而 ReadTable 在 100 以上不可行。 | 最接近「先定位 schema/cell 再回答」；但由程式輔助 QA，不是逐欄位報告填寫，Mistral-Nemo 也略大於 10B。 | 全文 |
| Yue et al., 2024, arXiv 預印本, [Extract Information from Hybrid Long Documents](https://arxiv.org/abs/2412.20072) | GPT-3.5、GPT-4 | FINE、WIKIR、MPP 長混合文件數值擷取 | 檢索段數平均 RETA 精度：R@1 0.5293、R@2 0.6743、R@3 0.6993、R@5 0.6832、R@7 0.6563；無檢索 0.3757–0.5514（依 RETA 門檻）。PLAIN 表格序列化平均 0.6993，高於 HTML 0.5085。 | 支持「先切再擷取」與簡潔表格文字化；但不是網頁 agent，模型非小型開放模型。 | 全文 |
| Kerboua et al., 2025, arXiv 預印本, [LineRetriever](https://arxiv.org/abs/2507.00210) | GPT-4.1 與 GPT-4.1-mini（大小未公開） | WorkArena L1、WebLINX、WebArena | GPT-4.1 bottom truncation：52.7%／13.9%／32.3%；embedding chunk retrieval：19.4%／10.0%／7.8%；4.1-mini LineRetriever+structure：49.1%／13.7%／30.2%，裁減 30%／18%／24%。 | web navigation，不是抽取填表；但直接比較底部截斷、embedding 檢索、LLM 規劃感知檢索。樣本為 WorkArena 330 任務、WebArena 381 任務；WebLINX 為單步任務。 | 全文 |
| Kerboua et al., 2025/2026, arXiv 預印本, [FocusAgent](https://arxiv.org/abs/2510.03204) | backbone：GPT-4.1、Claude-3.7、Qwen3-235B-A22B；retriever：GPT-4.1-mini、GPT-5-mini、Qwen3-8B、Qwen3.5-9B | WorkArena L1（330 任務）、WebArena（381 任務） | GPT-4.1 backbone：bottom truncation 53.6%，Qwen3.5-9B retriever 48.8% 且裁減 63%，4.1-mini retriever 51.5% 且裁減 56%；BM25/embedding 依 chunk 設定在 42.4–53.3%。Qwen3-235B backbone 從 27.0% 升至 Qwen3.5-9B retriever 的 34.2%。 | 與我們最接近的是「小模型當證據選取器」；不過行動模型多半不是 10B 以下，且任務是操作網站。 | 全文 |
| Wang et al., 2026, arXiv 預印本, [SPIRE](https://arxiv.org/abs/2604.20849) | BGE-Large-EN retriever；LLM judge（型號依原文設定） | HTML QA citation retrieval，HotpotQA／ASQA | 在 1000-token citation budget 下，SPIRE helpful citation ratio 為 538/822=0.655 與 1673/2058=0.813；同預算 embedding-only 的 per-citation ratio 約 0.215/0.615。 | 只評估 citation 是否有幫助，不是最終答案正確率；judge 是 LLM。重要性在於保留 HTML 祖先、表頭、列／欄 scaffold。 | 全文 |

**短評：**「先檢索再回答」在長表格與長文件上有穩定動機，但方法必須保留結構。純 embedding chunk 或只看語意相似度在 web agent 上可大幅落後；LineRetriever 的 embedding chunk retrieval 在 WorkArena 只有 19.4%，而 bottom truncation 52.7%。這不是說檢索無用，而是說檢索單元與上下文 scaffold 錯了會很糟。對我們的足球表格，列標籤、欄標題、同列儲存格關係就是核心 scaffold。

### B. 位置核對、行列儲存格引用與錯誤偵測

| 文獻 | 模型與大小 | 任務與資料集 | 主要數字 | 與我們情境的差異 | 閱讀範圍 |
|---|---|---|---|---|---|
| Yang et al., 2026, ACL, [When LLMs Read Tables Carelessly](https://aclanthology.org/2026.acl-long.762/) | Qwen3-1.7B/4B/8B、Qwen2.5-7B、Distill-Qwen-7B、Distill-Llama-8B、Llama4-Scout、gpt-oss-20b；critic 為 Qwen3-4B | WTQ、TableBench、FinQA、SciTab、ToTTo | DRE 在所有 1.7B–20B 模型出現。Qwen3-8B 在 WTQ accuracy 77.14%、DRE rate 14.04%；Distill-Qwen-7B 在 WTQ DRE rate 46.04%。Critic-4B 在 3,600 個平衡片段上 overall F1 78.16%，未訓練 Qwen3-4B 為 69.51%。用 Critic-4B rejection sampling，Distill-Qwen-7B/TableBench full accuracy 54.77→61.66，DRE rate 46.86→32.45。 | 最接近「小模型表格引用錯誤」；但 critic 是訓練出來的語義判斷器，不是單純位置／子字串比對。judge 標籤由 Sonnet-3.7+ground truth 產生，人工抽查 100 例平均準確 92.67%。 | 全文 |
| Mathur et al., 2024, EMNLP Demo, [MATSA](https://aclanthology.org/2024.emnlp-demo.26/) | GPT-4o 與多 agent pipeline；retriever 含 SentenceBERT | FAST-Tab row/column attribution；TabCite（FetaQA、Totto、AITQA） | row/column F1：FetaQA 0.78/0.91，Totto 0.79/0.75，AITQA 0.88/0.61；均高於 post-hoc retrieval 與 GPT-4o in-context baseline，摘要稱提升 8–13 個百分點。 | 是事後把答案 attribution 到列／欄，不是產生答案時使用；錯誤偵測能力未直接以 TP/FP 報告。 | 全文 |
| Anonymous, 2026, arXiv 預印本, [Understanding Errors in LLM-Based QA over Imperfect Tables](https://arxiv.org/abs/2610.04687) | Qwen Plus、GLM-4.5-Air、MiniMax-M2.5、GPT-5 Mini、DeepSeek-V4.1-Flash（大小多未公開） | RADAR-T imperfect-table QA；313 個實例，另 154 個人工 reviewed instances | row order 改變會改變 error discovery；critical rows 靠近表格後方時 complete discovery 較高。只標出錯誤位置不足以修好答案：repaired 比 error-marked 在 code-assisted QA 高 39.0–59.1 個百分點。GBDI 在 313 例上比 code agent 高 3.8–18.5 個百分點。 | 研究的是表格本身有錯，不是模型抄錯；但直接顯示「位置」會影響發現，且定位與修正是兩件事。 | 全文 |
| Gajjar & Subramaniakuppusamy, 2026, SURGeLLM workshop, [RSAT](https://aclanthology.org/2026.surgellm-1.7/) | Qwen2.5 1.5B/3B/7B、Llama3 1B/3B/8B | Table reasoning with cell-level citations | RSAT 平均 faithfulness 0.826 vs. SFT 0.224，citation validity 0.992、format 0.993；Answer F1 平均 +0.09。post-hoc attribution format success 平均僅 12.7%。去掉 faithfulness reward 時 faithfulness 從 0.97 降至 0.03。 | 需要 SFT+GRPO 訓練，不是零設定 prompting；但對 1–8B 的格式負擔與整合式引用提供最直接證據。 | 全文 |

**短評：**位置核對最適合抓「同頁抄錯列」「錯欄」「漏掉必要列」這類機械錯型；它不適合單獨判斷語義等價、單位、範圍聚合或計算錯。Critic 有效不代表簡單 substring match 有效；兩者要分開量。特別是正確答案若用不同格式、四捨五入、千分位、縮寫或衍生計算值，位置核對可能誤擋，所以實驗必須分開報 recall、precision、not_locatable，而不能只報 accuracy。

### C. 引用、證據位置與答案正確率

| 文獻 | 模型與大小 | 任務與資料集 | 主要數字 | 與我們情境的差異 | 閱讀範圍 |
|---|---|---|---|---|---|
| Gao et al., 2023, EMNLP, [ALCE](https://aclanthology.org/2023.emnlp-main.398/) | ChatGPT、GPT-4、LLaMA-13B、Vicuna-13B、Chat-13B/70B | ASQA、QAMPARI、ELI5；每個 dataset 取 1,000 dev examples | ASQA 上 ChatGPT Vanilla correctness 40.4、citation recall 73.6；summary correctness 43.3 但 citation recall 68.9。Vicuna-13B correctness 31.9、citation recall 51.1。作者指出 closed-book correctness 可接近或超過 open-book，但 post-hoc citation 很差；open-book 會受無關段落分散注意。 | 主要是長文回答與大模型，不是逐欄位抽取；但直接反駁「有引用就會更準」。 | 全文 |
| Slobodkin et al., 2024, ACL, [Attribute First, then Generate](https://aclanthology.org/2024.acl-long.244/) | Gemini prompting；Primera 447M fine-tune | Multi-document summarization、long-form QA | LFQA 中 AttrFirst-CoT RougeL 38.6、AutoAIS 89.3、平均 citation 長度 48.2 tokens；ALCE 為 35.2、49.8、2153.3 tokens。人評 LFQA attribution AIS 94.4 vs. 87.6，核查時間 35s vs. 59s。MDS 中 attribution accuracy 不一定較高。 | 先選 spans 再逐句生成，近似「框架先找片段」；但輸出是長文，不是表格欄位，且 Gemini 非小模型。 | 全文 |
| Wang et al., 2026, NeurIPS 2026 Long-Context Workshop（arXiv 版本）, [Are Finer Citations Always Better?](https://arxiv.org/abs/2604.01432) | Llama-3.1-8B、GPT-OSS-20B、Llama-70B、GPT-OSS-120B | attributed generation；47,297/60,976 generated statements 納入 volume-controlled analysis | sentence-level 通常最差，paragraph-level 最佳；從最細到最佳 granularity，attribution 增益 +18–59%，整體 correctness 變化 -2.3% 到 +4.4%。Llama-8B attribution +27.8% 時 correctness -2.3%。 | 文件已完整提供，沒有 retrieval noise；因此分離的是引用粒度本身，不是檢索品質。 | 全文 |
| He et al., 2025, arXiv 預印本, [Citation Failure](https://arxiv.org/abs/2510.20303) | 18 個 LLM，0.6B–120B，含 Llama/Qwen/GPT | CiteControl（RepliQA、BoolQ-M、MuSiQue、NeoQA）與 transfer datasets | 正確回答上的 citation recall 高於未過濾結果；>3B 在單文件 reasoning 近乎 >95，但小模型較低；multi-document reasoning 所有模型都下降。生成、attention、retrieval 三者結合平均最好。 | 引用是文件索引，不是逐字 quote；但說明「答對」與「能指出證據」是兩個能力。 | 全文 |
| Bose, 2026, Zenodo software／evaluation record v1.0.0（非期刊）, [Verbatim evidence quotes and answer correctness](https://doi.org/10.5281/zenodo.23450167) | Qwen3-1.7B、0.6B、4B-Instruct-2507 | Evidence Inference 2.0 official test split；1,209 eligible prompts，BM25 passages、1024-token budget | 下列數字取自 v1.0.0（只含三個本地 Qwen 模型；v1.1.0 另加入前沿 API 模型）：Qwen3-1.7B 的 928 個答案帶有確實存在的 quote，其中 423 個 label 錯（45.6%，95% CI 41.8–49.3）；quote-overlap 不能區分對錯。Qwen3-4B-Instruct-2507 仍有 213/1,039 個 quote-backed answers 錯（20.5%）。 | 醫學 trial direction 三分類，不是 HTML 表格；但直接測「verbatim quote 是否能當正確性 gate」，且是本地小模型。 | 專案頁全文＋v1.0.0 Zenodo metadata |

**短評：**證據引用最有把握的用途是「讓人或外部程式查核」，不是「讓答案自動變準」。若要它改善正確率，較可行的機制是：先選證據再生成、在生成過程中整合引用、或使用訓練過的結構化輸出／critic。事後要求小模型把自由形式答案映射回精確位置，RSAT 的 post-hoc 格式成功率只有 12.7%，這是很強的警訊。

### D. 截斷、壓縮與長上下文處理

| 文獻 | 模型與大小 | 任務與資料集 | 主要數字 | 與我們情境的差異 | 閱讀範圍 |
|---|---|---|---|---|---|
| Liu et al., 2024, TACL, [Lost in the Middle](https://aclanthology.org/2024.tacl-1.9/) | GPT-3.5-Turbo、Claude-1.3、MPT-30B 等 | multi-document QA 2,655 queries；synthetic key-value retrieval | 相關文件在開頭或尾端時表現最好，在中間顯著下降；GPT-3.5-Turbo 多文件 QA 最差可降超過 20%，20/30 文件設定甚至低於無上下文。 | 不是工具輸出截斷本身，但解釋為何「留尾端」或「塞全文」會漏頁首表格。 | 全文 |
| Xu et al., 2024, ACL Findings, [Concise and Precise Context Compression for Tool-Using LMs](https://aclanthology.org/2024.findings-acl.974/) | fine-tuned LLaMA（大小依原實驗） | API-Bank、APIBench tool documentation | selective + block compression 在最高 16× compression ratio 下接近 no-compression upper bound；overall compression 隨 ratio 增加明顯下降。刪除非關鍵資訊會顯著傷害表現。 | 壓縮的是工具文件而非工具輸出；但支持「關鍵原文 token 要原樣保留，不能全靠摘要」。 | 全文 |
| Xiao et al., 2026, arXiv 預印本, [Beyond Token Savings](https://arxiv.org/abs/2609.32961) | Qwen3.5-35B-A3B、Devstral、GLM-4.7-Flash | SWE-bench Verified 100 issues、Terminal-Bench 40 tasks；近 35,000 agent runs | compression 都省 token，但 SWE-bench 成功率從低於 full context 11.0 pp 到高 0.7 pp 不等。Terminal-Bench 多數政策 token 約為 full context 的 1/3，但 11/12 政策成功率低 5–13 pp，且 latency 可為 1.2–1.8×。同樣 token 量可差約 12 pp resolve rate。 | coding agent，不是瀏覽抽取；但它是少數系統性拆開「壓什麼、何時壓、壓多少」的實證。 | 全文 |
| Chaturvedi et al., 2026, arXiv 預印本, [DTOC](https://arxiv.org/abs/2609.26121) | Sonnet 4.6、GPT-5.4、GPT-5.5 等 | DeepSWE agent tasks | 對 responsive models，DTOC 減少 input tokens 10.3%/12.7%、steps 2.4%/32.3%，solve rate 分別 2.5×/1.5×，cost per solved task 3×/3.5× 更低；其他模型結果混合。ablation 顯示 disable-only compression 較差，可逆恢復重要。 | 模型與任務都偏 coding agent，且結果高度 model-dependent；但「完整保存在外部、上下文中放可恢復引用」正對應長輸出處理。 | 全文 |

**短評：**我們觀察到的「只留尾端」不是小問題。若表格在頁首，留尾端等於確定性刪除答案來源。文獻支持的最佳實務不是讓模型反覆重抓整頁，而是：框架保存完整輸出；提供分頁／範圍讀取；上下文內放小而可逆的引用；若要壓縮，保留原始數值、行列標籤與結構 token。

### E. 反面證據與適用邊界

1. **強模型長上下文可贏過 RAG。** Li et al. 2024 顯示 Gemini/GPT-4O 的 LC 平均分高於 RAG；RAG 的優勢主要是成本與超長輸入，而非必然正確率。這意味著若未來模型上下文與能力提高，框架預定位的收益要重測。
2. **小模型不一定會用檢索內容。** Pandey 2026 arXiv 預印本 [Can Small Language Models Use What They Retrieve?](https://arxiv.org/abs/2603.11513) 在 1,000 題 NQ+HotpotQA 中測 360M–8B：oracle passages 下，Unknown 題 7B 也只有 14.6% EM，1.5B 10.0%，360M 0%；對 Known 題，加入 retrieval 使 7B 從 100% 掉到 58.4%（oracle）或 48.8%（dense）。此研究的 Known/Unknown split 以 no-retrieval 答案分組，且部分樣本較小（360M Known 只有 11 題），但 oracle failure 的定性警告重要。（全文）
3. **無關或高相似干擾段會傷害小模型。** Cuconasu et al. 2024 CEUR workshop paper [Rethinking Relevance](https://ceur-ws.org/Vol-3802/paper23.pdf) 顯示 Llama2-7B-Chat 上，高分的非相關干擾文件會降低 RAG 表現；後續 workshop 報告中，Llama-3.2-3B 在 relevant passage 單獨 82.6% 時，加入 hard distractor 降至 71.5%，Llama-3.1-8B 從 80.6% 降至 73.9%。（第一份全文；後者只讀到 workshop PDF 節錄）
4. **裁切不是越多越好。** LineRetriever 與 FocusAgent 都顯示 embedding/BM25 對 chunk size 與任務目標措辭敏感；LineRetriever 作者明確指出 aggressive pruning 會破壞 AxTree 結構與語義連貫，加回 structure 後表現回升。
5. **細粒度引用不是越好。** granularity 研究顯示 sentence-level citation 常最低，paragraph-level 較佳；對人類容易核對的粒度，未必是模型能穩定產生 faithful attribution 的粒度。

### F. 路由與級聯現況（簡述）

Dekoninck et al., 2024–2026, arXiv 預印本, [A Unified Approach to Routing and Cascading for LLMs](https://arxiv.org/abs/2410.10347)（全文）把 routing 與 cascading 統一為 cascade routing。主要結論是：模型選擇策略的收益高度依賴 quality estimator。RouterBench 上 cascade routing 比 baseline 高 1–4 個百分點，相對改善 13–80%，但高 noise 時差距縮小；在 quality estimation 較差的 realistic benchmarks 上，優勢明顯變窄。對我們的含意是：若「這份抽取是否可信」的估計器本身不準，把小模型升級到大模型或重跑的路由只會把雜訊放大；因此應先建立可離線驗證的 error detector，再談路由。

## 3. 對我們下一步的含意

### 值得做的三個方向

1. **離線比較 NAIVE_ANY、SCOPED_SNIPPET、SCOPED_ROW。**  
   比較：在相同已填報告行上，值出現在任意頁面、標籤定位片段、同列 HTML row 的 TP/FN/FP/TN、not_locatable 與誤擋率。最可能失敗的原因：定位片段丟掉表頭或成對整數的一部分，造成正確行被誤擋；或定位器本身用了交付值，形成循環論證。最便宜的先行檢查：先用合成頁面與少量已標錯行做 frozen confusion matrix，確認 paired integers、同頁別列、子字串巧合三類行為。後續內部資料：這項離線比較已在 `ops/redo/audit/locator_offline_20261129/` 與 [PR #112](https://github.com/cosmopig/Vacant/pull/112) 完成；初步結果是片段範圍未過事前門檻、表格列範圍較好，因此本方向應改成針對列範圍做下游抽取驗證。

2. **固定 9B 模型，測「框架預定位片段」的不同表示法。**  
   比較：原始 HTML row、PLAIN 序列化 row、row+欄表頭 scaffold、模型自行瀏覽；指標是整份全對、逐欄位正確率、token、成本、DRE rate。最可能失敗的原因：模型拿到正確片段仍不會用，或片段太短造成上下文不足。最便宜的先行檢查：把已定位片段人工分為「足以回答／缺表頭／缺鄰近欄／缺整列」四類，先測模型在足以回答片段上的上限。

3. **把位置核對當外部 critic，不要求模型自證。**  
   比較：無核對、模型自我 quote、外部行列核對、行列核對+小型語義 critic；指標分開報錯行 recall、正確行誤擋、not_locatable、修正後整份全對。最可能失敗的原因：外部核對只會字串匹配，誤擋格式等價答案；語義 critic 又引入新的判斷錯。最便宜的先行檢查：對現行判定器漏掉與誤標的行做錯型分類，確認哪一類真能由行列位置機械判定。

### 不建議的三個方向

1. **不要求小模型事後產生逐字 quote 或精確 cell citation 當主要正確性 gate。** RSAT 的 post-hoc format success 平均只有 12.7%；Bose 的小模型結果也顯示 quote 存在但答案錯的比例很高（Qwen3-1.7B 為 423/928）。
2. **不做純 embedding/BM25 的任意 chunk retrieval 當唯一證據定位器。** web agent 實驗中它對 chunk size 與查詢措辭敏感，且會丟掉頁面狀態與結構；表格任務至少應保留 row/column scaffold。
3. **不先做大小模型級聯產品化。** 級聯的收益依賴 quality estimator；在沒有獨立驗證的錯誤偵測器之前，路由只會把不確定性轉成更高成本。

## 4. 沒查到或沒把握的地方

- 沒有找到 2022–2026 年直接以「10B 以下本地模型填寫長 HTML 表格，框架預定位 vs. 模型自行瀏覽」為主題、並報整份全對率的配對實驗。最接近的是 TableRAG、AIE、LineRetriever/FocusAgent，但任務或模型規模都不完全相同。
- 位置核對的公開研究多評估 citation/attribution 品質，少直接報「對正確答案的誤擋率」與「not_locatable」；這正是我們需要自行離線量的部分。
- 多數 2026 論文仍是 arXiv 預印本或 workshop，尚未看到長期複製；尤其是 DTOC、SPIRE、imperfect-table QA、granularity 研究。
- FocusAgent 與 LineRetriever 的閉源模型無公開參數量，不能把效果直接歸因於「小模型」；其中 Qwen3.5-9B retriever 是最接近我們規模的證據，但 backbone 不是同規模。
- ALCE、Attribute First 等長文生成工作與逐欄位結構化抽取有明顯差距；本文只把它們用作引用機制與生成順序的證據。
- 未找到專門比較「工具輸出只留開頭 vs. 只留尾端」的受控實驗；現有證據主要由長上下文位置偏誤、web agent bottom truncation、以及 context compression 研究間接支持。
