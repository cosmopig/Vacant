# 題目 B：哪些輸出需要人看——選擇性預測、棄答、分流與人機協作（文獻缺口查核）

查閱日期：2026-11-30。逐篇查證欄位在同名 JSON：`docs/research/GAP_B_SELECTIVE_REVIEW_20261130.json`（58 篇；2024–2026 年 37 篇；綜述 7 篇；其中 38 篇只讀摘要，已逐篇標示）。
本文件不含新實驗；所有 Vacant 數字取自 repo 內既有結論檔與事後分析，事後分析本身是描述性、非預註冊。

## 1. 一頁結論

**一句話：「用判定器決定哪些輸出要人看」這件事的框架已經被做完了；「不用模型的規則判定器＋局部修復之後，再拿同一個判定器分流」的殘餘風險量測，在我們讀到的文獻裡沒有人做過，但它的每一個零件都有人說過。**

### 1.1 已經被做到什麼程度

| 子題 | 成熟度 | 依據（見第 2 節） |
|---|---|---|
| 選擇性預測與 risk–coverage | 理論與評估方法都成熟（2010 起），2024 年仍在修正評估指標 | El-Yaniv 2010、Geifman 2017、Traub 2024（AUGRC）、Hendrickx 綜述 |
| LLM 棄答 | 2024–2026 大量工作，已有 TACL 綜述 | Wen 2025 綜述、Feng 2024、Luo 2026 |
| 對「被接受者錯誤率」做統計控制 | 2024–2026 熱門；已知 marginal 不等於條件化、分布偏移下不穩健、嚴格門檻下輸出變空 | Mohri 2024、Cherian 2024、Gui 2024、Chen 2026、Wang 2026、Mohandas 2026 |
| learning to defer／路由 | 理論成熟；已有 SLM→LLM 路由研究 | Madras 2018、Mozannar 2020、Montreuil 2024、Chuang 2025 |
| 人看了是否真的會找錯（automation bias） | 人因與 HCI 已有大量證據：人會過度依賴、解釋會增加接受度而非找錯率 | Parasuraman 2010、Goddard 2012、Bansal 2021、Buçinca 2021、Si 2024、Wen 2024 |
| 修到通過判定器為止，剩下的錯集中在判定器盲點 | 程式修復領域 2015 年就系統量測；LLM 重抽與 RLVR 在 2024–2026 給出理論與實測 | Smith 2015、Qi 2015、Stroebl 2024、Moya 2026、Gao 2023 |
| agent 執行期規則與軌跡失敗偵測 | 2025–2026 快速出現；規則式執行期檢查已有 ICSE 論文；也已有「攔得住但修不好」的反面結果 | AgentSpec 2026、Verifier Tax 2026、VReAct 2026、Who&When 2025、MAST 2025 |

### 1.2 還剩什麼沒人做或沒做好（就我們讀到的 58 篇與 PR #120 的 13 篇而言）

1. **無模型規則分流器的 risk–coverage 報告**：讀到的規則式工作（Abedjan 2016、AgentSpec、OpenCodeReview、測試閘門類）都報告攔截率、precision/recall 或人工驗證量，**沒有一篇對 LLM 輸出畫出規則分流器的 risk–coverage 曲線或 AUGRC**。conformal 類工作有完整的風險控制，但分數都來自模型或 NLI。
2. **修復之後再分流的殘餘風險**：統計控制類文獻假設判定器看的母體不變（可交換性）；程式修復與重抽類文獻量的是「通過驗收但錯」的比例，沒有把「修復 → 同一判定器重新分流 → 人只看被標的」這三步串起來量審核量與殘餘風險的取捨。
3. **小型本機模型＋外部頁面證據＋行鎖定的修復**：Verifier Tax（GLM-4-9B）顯示小模型被擋後很少恢復；本實驗 L 臂在退回時附頁面片段、鎖住其餘行，結果方向相反。這個差別的成因沒人拆過。

### 1.3 以我們的條件真的做得到的缺口

我們有：小型本機模型（qwen3.5-9b）、不用模型的判定器、預註冊對照（S、R）、完整 agent 執行紀錄（抓過哪些頁面）、正式批與複製批兩批事後人工標註。
- **做得到且成本最低**：缺口 1 與 2——用既有的 c0／L 輸出與人工標註，畫規則分流器的 risk–coverage 曲線、在相同 coverage 下比較 c0 與 L，GPU 成本為零（見第 4 節實驗 1）。
- **做得到但要新跑一批**：把判定器盲點（值在頁面上但填錯位置）補一條無模型規則，在新批上預註冊檢驗殘餘風險是否下降（實驗 2）。
- **做得到但需要真人**：量「判定器說沒問題」對人類審核找錯率的影響（實驗 3）。
- **做不到或不值得**：自建新的 conformal 理論、訓練學習式延後器、以 LLM 當判定器（見第 5 節）。

### 1.4 三個特別問題的直接回答

**(i)「修復之後，被放過的有錯報告占比反而上升」有沒有名字？**

沒有找到一個專指這件事的正式名稱，但它可以完全用既有概念描述，而且方向是文獻預期的：

- 這個量本身在選擇性預測裡叫 **selective risk**；LLM 文獻近期稱 **selection-conditioned error rate（SCER）**（Wang 2026）或「被接受生成中的幻覺機率」（Mohandas 2026）。Traub 2024 的 AUGRC 是它沿 coverage 的平均（「未被偵測失敗的平均風險」）。
- 上升的機制在程式修復稱 **patch overfitting／plausible but incorrect patch**（Smith 2015、Qi 2015）；在 LLM 重抽稱 **verifier false positives 對重抽的上限**（Stroebl 2024：重抽到通過為止無法降低假陽性機率）；在 RLVR 稱 **accepted errors**，且只靠判定器自身的觀察無法偵測（Moya 2026）；更一般是對代理指標的 **Goodhart／overoptimization**（Gao 2023）；判定器輸出改變它之後要看的母體，類比 **performative prediction**（Perdomo 2020）。
- 用 risk–coverage 座標重算 repo 內的數字（分母是全部報告；「放行」＝判定器沒標）：

| 批次 | 臂 | 放行（coverage） | 放行中有錯（selective risk） | 有錯中被放行 | 需人看 |
|---|---|---|---|---|---|
| 正式 | c0 | 90/156（57.7%） | 4/90（4.4%） | 4/69（5.8%） | 66/156 |
| 正式 | L | 130/156（83.3%） | 12/130（9.2%） | 12/37（32.4%） | 26/156 |
| 複製 | c0 | 84/160（52.5%） | 1/84（1.2%） | 1/77（1.3%） | 76/160 |
| 複製 | L | 133/160（83.1%） | 8/133（6.0%） | 8/35（22.9%） | 27/160 |

  解讀：修復讓 coverage 大幅上升、總錯誤數下降（69→37；77→35），但放行中的錯誤率也上升，而且**放行中的有錯報告絕對數增加**（4→12；1→8）。行層級上判定器沒標的錯行在修復前後數量不變（正式 20 行、複製 19 行；正式批事後分析指出是同一批行，因為那些行被鎖住）；原本因別的行被標而整份送人看的報告，修好被標行後就「整份放行」，連同那條沒被標的錯行一起放行。這不是新現象，是「選擇規則不變、母體被選擇規則改變」的直接後果。**要說 L 比 c0 好，必須在相同 coverage 下比 selective risk，或比 AUGRC，不能比單一操作點。**

**(ii) 用不含模型的規則當分流器、並報告 risk–coverage 的工作有哪些？**

在讀到的文獻中**查不到**同時滿足「規則判定、不用模型」與「報告 risk–coverage 曲線」的工作。最接近的是：
- 規則判定但不畫 risk–coverage：Abedjan 2016（資料錯誤偵測工具，報 recall 上界與人工驗證量）、AgentSpec 2026（執行期規則，報攔截率）、Verifier Tax 2026（政策中介，報 SR/SSR/USR）、OpenCodeReview 2026（規則分派審查範圍）、Smith 2015／Qi 2015／EvalPlus 2023／Stroebl 2024（測試當閘門，報過擬合或假陽性）；PR #120 已查的 QUIP-Score 與 CAMS（逐字出處比對）。
- 畫「審查量 vs 抓到的錯」曲線但判定器是統計模型：Kamei 2013（20% 審查量找到 35% 缺陷誘發變更）。
- 畫 risk–coverage 但分數來自模型或 NLI：Kamath 2020、Chen 2026（輕量 entailment 驗證器）、所有 conformal 類。
- 規則當弱訊號合併成分數：Snorkel 2017（沒有用在分流）。

原因之一是結構性的：0/1 規則只有一個操作點，沒有可排序的分數就畫不出曲線。把多條規則的觸發數／種類合成分數，就能畫（實驗 1）。

**(iii) 對小型本機模型有沒有特別的結論？**

有，三條，且方向一致：
1. **小模型的自報信心是較弱的分流訊號**：Kadavath 2022、Xiong 2024 都報告校準與失敗預測隨模型能力改善；Luo 2026 要用 RL 才把 7–8B 的選擇性排序拉起來。這支持本實驗改用外部、無模型的訊號。
2. **便宜的外部比對可以不輸模型自評**：Chen 2026（Qwen3 0.6B–32B、Llama-3.2 1B/3B）輕量 entailment 驗證器追平或勝過 LLM 信心分數、FLOPs 少百倍以上；MiniCheck（770M）grounding 檢查達 GPT-4 級、成本低約 400 倍；Chuang 2025 顯示 SLM 高信心子集的準確率接近 LLM。
3. **小模型被擋下後的修復能力有限**：Verifier Tax（GLM-4-9B、GPT-OSS-20B）攔截可達 94%，但攔截後恢復率約 21% 到接近 0%；LasRepair 指出直接把模型輸出當修復會引入不可靠修正。這與本實驗事後分析「專用解析程式直接填比模型重寫好」（正式批 E-b 133/156 vs L 119/156）同向。


## 2. 分類文獻表

每列只放判讀所需欄位；正式出處、連結、讀過的節次、任務指標、作者限制等完整欄位見同名 JSON。「閱讀」欄：摘＝只讀摘要，部＝部分全文。


### A 選擇性預測／risk–coverage／棄答（10 篇）

| # | 文獻（出處，年） | 閱讀 | 訊號 | 判定者 | ≤10B 本機模型 | 成本／人力數字 | 主要結論 | 與本實驗的關係 |
|---|---|---|---|---|---|---|---|---|
| 1 | [On the Foundations of Noise-free Selective Classification](https://www.jmlr.org/papers/v11/el-yaniv10a.html)（JMLR 11(53):1605–1641，2010） | 摘 | 分類器是否棄答的選擇函數 | 規則化的理論選擇函數（非人） | 否 | 無 | 把 selective classification 形式化為 risk–coverage 取捨，在無雜訊設定下給出理論刻劃。 | risk–coverage 是本實驗『只看被標的』政策的標準座標系；這一塊的理論在 2010 年已成熟。 |
| 2 | [Selective Classification for Deep Neural Networks](https://arxiv.org/abs/1705.08500)（NeurIPS 2017（arXiv 1705.08500），2017） | 部 | softmax 最大值、MC-dropout 信心 | 依校準資料挑門檻的規則（SGR） | 否 | 有：ImageNet top-5 錯誤 2%、機率 99.9% 下約 60% coverage | 可在校準資料上挑門檻，對『被接受者的錯誤率』給有限樣本上界。 | 本實驗判定器是 0/1 輸出，沒有可排序分數，因此無法直接套 SGR 這類門檻挑選；要畫 risk–coverage 曲線得先造分數。 |
| 3 | [Selective Question Answering under Domain Shift](https://aclanthology.org/2020.acl-main.503/)（ACL 2020（2020.acl-main.503），2020） | 部 | QA 模型機率＋額外特徵 | 另外訓練的校準器（隨機森林類分類器） | 否（非生成式 LLM） | 有：80% accuracy 時 coverage 56.1%，直接用機率為 48.2% | domain shift 下 softmax 機率過度自信；拿少量 OOD 資料訓練校準器能改善『答或不答』的選擇。 | 支持『用答案以外的訊號決定誰要人看』，但它的訊號仍來自模型；本實驗的訊號是頁面字串比對。 |
| 4 | [Overcoming Common Flaws in the Evaluation of Selective Classification Systems](https://arxiv.org/abs/2407.01032)（arXiv 2407.01032（本次未查到正式出處），2024） | 部 | 13 種信心分數函數（CSF） | 分數＋門檻 | 否 | 無 | AURC 有缺陷；AUGRC 可解讀為『未被偵測的失敗』的平均風險；6 個資料集中 5 個的方法排名因此改變。 | 本實驗量到的『放過的有錯報告』正是 AUGRC 想量的量；建議用它而不是單一操作點比較 c0 與 L。 |
| 5 | [Know Your Limits: A Survey of Abstention in Large Language Models](https://aclanthology.org/2025.tacl-1.26/)（TACL 2025（2025.tacl-1.26；arXiv 2407.18418），2025） | 部 | 查詢、模型、人類價值三面向的棄答訊號 | 依各文而定（綜述） | 綜述未特別區分 | 無 | 以查詢／模型／人類價值三個角度整理 LLM 棄答；跨任務、跨領域的棄答能力與情境化棄答仍未解。 | 綜述（題目 B 必讀）。它整理的訊號多半來自模型本身，沒有以 agent 自己抓過的頁面當外部依據的類別。 |
| 6 | [Don't Hallucinate, Abstain: Identifying LLM Knowledge Gaps via Multi-LLM Collaboration](https://aclanthology.org/2024.acl-long.786/)（ACL 2024（2024.acl-long.786），2024） | 部 | 多個 LLM 合作／競爭後的一致與否 | LLM | 是：Mistral-7B | 有：abstain accuracy 最多提升 19.3%（相對 11 個基線） | 多模型合作比單一模型的自我反思或機率門檻更能找出知識缺口。 | 有 7B 先例，但判定由 LLM 做；本實驗刻意不用模型。 |
| 7 | [Aligning Language Models with Selective Prediction](https://arxiv.org/abs/2607.03528)（arXiv 2607.03528（作者自述 NeurIPS 2026 接受），2026） | 部 | 模型輸出的信心 | LLM 自己（以 RL 對齊後的信心） | 是 | 無 | 以 AURC 為目標用 RL 對齊（RLSR），改善 7–8B 模型的選擇性預測排序。 | 小模型自報信心可以被訓練得較好排序，但需要訓練與標註；本實驗的無模型判定器不需要。 |
| 8 | [Stability-Compensated Threshold Calibration for Selection-Conditioned Risk Control in Large Language Models](https://arxiv.org/abs/2611.21384)（arXiv 2611.21384（預印本），2026） | 部 | 不確定性分數＋門檻 | 統計門檻挑選規則 | 未查 | 無 | 啟發式門檻不能控制『被接受者中的錯誤率』；LEC 的經驗門檻挑選規則可違反母體 SCER 目標（給出精確反例），提出 SC-LEC。 | SCER 是本實驗『放過的報告中有錯比例』最接近的正式名稱（見結論 (i)）。 |
| 9 | [Machine Learning with a Reject Option: A Survey](https://arxiv.org/abs/2107.11277)（arXiv 2107.11277 v3（2024 修訂；本次未查到期刊頁），2024） | 摘 | ambiguity 與 novelty 兩種拒答條件 | 依各文而定（綜述） | 綜述未特別區分 | 無 | 把拒答分成 ambiguity／novelty，整理預測品質與拒答品質的評估法，以及 separated／dependent／integrated 三類拒答器架構。 | 綜述。本實驗的判定器屬於『separated rejector』：與產生器分離、事後檢查。 |
| 10 | [Chance-Constrained Inference for Hallucination Risk Control in Large Language Models](https://arxiv.org/abs/2602.01637)（TMLR 2026（arXiv 2602.01637），2026） | 摘 | 重複取樣下的違規頻率 | 序列式、anytime-valid 統計檢定 | 未查 | 無 | 以信心為基礎的選擇性預測一般而言不蘊含機率式風險上界；提出 chance-constrained inference 直接限制被接受生成中的幻覺機率。 | 和本實驗相同的關注點：被放行者裡的錯誤率，而不是整體錯誤率。 |

### B 延後給人或強模型（learning to defer／路由）（4 篇）

| # | 文獻（出處，年） | 閱讀 | 訊號 | 判定者 | ≤10B 本機模型 | 成本／人力數字 | 主要結論 | 與本實驗的關係 |
|---|---|---|---|---|---|---|---|---|
| 11 | [Predict Responsibly: Improving Fairness and Accuracy by Learning to Defer](https://arxiv.org/abs/1711.06664)（NeurIPS 2018（arXiv 1711.06664），2018） | 部 | 模型決定 pass 給下游決策者 | 學習而得的延後策略 | 否 | 無 | 把拒答推廣成考慮下游決策者（可能有偏誤）的 learning to defer；整體系統更準、偏誤更小。 | 『誰該看』要依下游人的能力決定，而不是只看模型；本實驗假設人看了就會找到錯，這一點文獻不支持。 |
| 12 | [Consistent Estimators for Learning to Defer to an Expert](https://arxiv.org/abs/2006.01862)（ICML 2020（arXiv 2006.01862），2020） | 部 | 分類器＋拒答器 | 學習而得 | 否 | 無 | 提出一致的代理損失，同時學分類器與延後器。 | 學習式延後需要專家標籤；本實驗的判定器不需要訓練，可作為無標註起點。 |
| 13 | [Optimal Query Allocation in Extractive QA with LLMs: A Learning-to-Defer Framework with Theoretical Guarantees](https://arxiv.org/abs/2410.15761)（arXiv 2410.15761（本次未查到正式出處），2024） | 部 | 查詢特徵 | 學習而得的路由策略 | 文中強調資源受限裝置；具體尺寸本次未逐一核對 | 有成本權衡曲線（本次未抄數字） | 把 EQA 查詢分配到不同能力與成本的模型，相較靜態基線改善準確率－效率取捨。 | 路由到強模型，而不是路由到人；與本實驗『路由到人』是同一框架的不同下游。 |
| 14 | [Confident or Seek Stronger: Exploring Uncertainty-Based On-device LLM Routing From Benchmarking to Generalization](https://arxiv.org/abs/2502.04428)（arXiv 2502.04428（本次未查到正式出處），2025） | 部 | 小模型的不確定性（probe、perplexity 等） | 學習的 probe 或分數門檻 | 是（研究主體就是 SLM） | 有效率－效能曲線（本次未抄數字） | Trained Probe、OOD Probe、Perplexity 是 SLM 路由的前三名；SLM 高信心的查詢，其準確率接近 LLM。 | 小模型可以靠內部訊號挑出『大概沒錯』的子集；本實驗則用外部頁面訊號，兩者可比較。 |

### C conformal 方法用在 LLM 輸出（8 篇）

| # | 文獻（出處，年） | 閱讀 | 訊號 | 判定者 | ≤10B 本機模型 | 成本／人力數字 | 主要結論 | 與本實驗的關係 |
|---|---|---|---|---|---|---|---|---|
| 15 | [Language Models with Conformal Factuality Guarantees](https://arxiv.org/abs/2402.10978)（arXiv 2402.10978（本次未查到正式出處頁），2024） | 部 | 子主張分數 | conformal 門檻＋人工標註的校準樣本 | 未查 | 有：需要的人工標註樣本很少（文中說法）；80–90% 正確率目標下保留多數輸出 | 把 LM 輸出正確性視為不確定性量化；conformal 對應到逐步刪去主張的 back-off。 | conformal factuality 的標準作法是『刪掉沒把握的主張』，本實驗是『把沒把握的行退回重寫』；後者在 conformal 框架下沒有對應的上界。 |
| 16 | [Large Language Model Validity via Enhanced Conformal Prediction Methods](https://arxiv.org/abs/2406.09714)（NeurIPS 2024（arXiv 2406.09714 自述），2024） | 摘 | 主張分數 | 條件化 conformal 程序 | 未查 | 無 | 先前 conformal LM 方法不是條件有效（隨主題變）、且分數不準時會刪掉大量正確主張；提出條件化 conformal 與可微分的分數改進。 | 本實驗的錯誤集中在特定文件／欄位，正是『marginal 不夠』的情形。 |
| 17 | [Conformal Alignment: Knowing When to Trust Foundation Models with Guarantees](https://arxiv.org/abs/2405.10301)（arXiv 2405.10301（本次未查到正式出處頁），2024） | 摘 | 訓練出的對齊預測分數 | conformal p 值＋資料決定的門檻 | 未查 | 無 | 用帶標籤參考資料訓練預測器，選出『輸出符合標準』的單位，並控制被選出者中不符合的比例。 | 這是最接近『哪些報告不用人看』的統計框架；差別是它需要有標籤的參考資料，本實驗的判定器不用。 |
| 18 | [Selection by Prediction with Conformal p-values](https://arxiv.org/abs/2210.01408)（JMLR 2023（arXiv 2210.01408），2023） | 摘 | 任意預測模型的分數 | conformal p 值＋多重檢定門檻（BH 類） | 不適用 | 無 | 包在任意模型外，篩選時控制錯誤選入比例，前提是可交換性。 | 把『免審』當成篩選問題的標準作法；可交換性在修復前後會被打破（修復改變了母體）。 |
| 19 | [Conformal Language Modeling](https://arxiv.org/abs/2306.10193)（ICLR 2024（arXiv 2306.10193），2024） | 摘 | 取樣候選的品質分數 | conformal 停止與拒絕規則 | 未查 | 無 | 校準取樣停止規則與拒絕規則，使輸出集合以指定機率含可接受答案，也可挑出各自正確的片段。 | 在元件（片段）層級做選擇，與本實驗在『行』層級做選擇對應。 |
| 20 | [Conformal Prediction for Natural Language Processing: A Survey](https://arxiv.org/abs/2405.01976)（TACL 2024（DOI 10.1162/tacl_a_00715；arXiv 2405.01976），2024） | 摘 | 依各文而定（綜述） | 依各文而定 | 綜述未特別區分 | 無 | 整理 conformal prediction 在 NLP 的方法、性質與應用及開放問題。 | 綜述。 |
| 21 | [Is Conformal Factuality for RAG-based LLMs Robust? Novel Metrics and Systematic Insights](https://arxiv.org/abs/2603.16817)（arXiv 2603.16817（預印本），2026） | 部 | 主張分數（LLM 信心或 entailment 驗證器） | conformal 門檻；分數由 LLM 或輕量 NLI | 是（多個 ≤10B） | 有：輕量 entailment 驗證器的 FLOPs 少 100 倍以上 | 高事實性目標下輸出變空洞；分布偏移與干擾文件下保障不穩健；輕量 entailment 驗證器追平或勝過 LLM 信心分數。 | 與本實驗兩點一致：便宜的外部比對訊號可以不輸模型自評；以及嚴格門檻下『可用性』崩掉。 |
| 22 | [Adaptive Retrieval, Selective Answers: Evaluating Conformal Factuality in Agentic RAG](https://arxiv.org/abs/2610.34872)（arXiv 2610.34872（預印本），2026） | 部 | 跨多輪檢索累積證據的相關分數 | conformal 門檻；主張分解與驗證由同一模型家族做 | 是：Llama-3.1-8B | 無 | agentic RAG 中，越嚴的 conformal 目標，事實支持越高、主張保留與非空回應越少；取捨隨模型與資料集變。 | 最接近本實驗的『agent 自己抓的證據』設定，但判定由模型做，且沒有退回重寫。 |

### D LLM 不確定性與校準（8 篇）

| # | 文獻（出處，年） | 閱讀 | 訊號 | 判定者 | ≤10B 本機模型 | 成本／人力數字 | 主要結論 | 與本實驗的關係 |
|---|---|---|---|---|---|---|---|---|
| 23 | [Language Models (Mostly) Know What They Know](https://arxiv.org/abs/2207.05221)（arXiv 2207.05221（預印本），2022） | 摘 | P(True)、P(IK) | LLM 自評 | 文中有規模序列；本次未核對最小尺寸 | 無 | 較大模型在合適格式下校準良好；自評 P(True) 隨規模改善。 | 『自評隨規模改善』意味小模型自評當分流器較弱，支持本實驗改用外部訊號。 |
| 24 | [SelfCheckGPT: Zero-Resource Black-Box Hallucination Detection for Generative Large Language Models](https://arxiv.org/abs/2303.08896)（EMNLP 2023（arXiv 2303.08896），2023） | 摘 | 多次取樣之間的一致性 | NLI／QA／n-gram／LLM 提示等變體 | 未查 | 無 | 無外部資料庫、黑箱，以取樣一致性偵測幻覺。 | 需要多次呼叫模型；本實驗刻意不用模型、改用 agent 已抓頁面。 |
| 25 | [Can LLMs Express Their Uncertainty? An Empirical Evaluation of Confidence Elicitation in LLMs](https://arxiv.org/abs/2306.13063)（ICLR 2024（arXiv 2306.13063），2024） | 摘 | 口語化信心、取樣一致性 | LLM 自評 | 未查 | 無 | LLM 口語化信心常過度自信；能力越強，校準與失敗預測越好，但仍離理想很遠。 | 直接支持：小模型的自報信心是弱分流訊號。 |
| 26 | [A Survey of Confidence Estimation and Calibration in Large Language Models](https://aclanthology.org/2024.naacl-long.366/)（NAACL 2024（2024.naacl-long.366），2024） | 摘 | 依各文而定（綜述） | 依各文而定 | 綜述未特別區分 | 無 | 整理 LLM 信心估計與校準的挑戰與技術進展。 | 綜述。 |
| 27 | [Benchmarking Uncertainty Quantification Methods for Large Language Models with LM-Polygraph](https://aclanthology.org/2025.tacl-1.11/)（TACL 2025（2025.tacl-1.11），2025） | 摘 | 多種 UQ 方法 | 依方法 | 未查 | 無 | LLM UQ 研究在技術與評估方法上零碎，提出統一基準。 | 評估方式本身以『拒答後品質』為核心，與 risk–coverage 同源。 |
| 28 | [Large Language Models Must Be Taught to Know What They Don't Know](https://arxiv.org/abs/2406.08391)（NeurIPS 2024（arXiv 2406.08391 自述），2024） | 摘 | 對正誤樣本微調後的不確定性估計 | 微調後的 LLM（LoRA） | 未查 | 有：約一千個已評分樣本即可超越基線 | 只靠提示不足以得到好校準；小量正誤樣本微調可得到可泛化的不確定性估計。 | 若要給本實驗的判定器加一個學習式分數，一千筆量級的標註是文獻中的參考量。 |
| 29 | [Uncertainty Quantification and Confidence Calibration in Large Language Models: A Survey](https://arxiv.org/abs/2503.15850)（arXiv 2503.15850（預印本），2025） | 摘 | 依各文而定（綜述） | 依各文而定 | 綜述未特別區分 | 無 | LLM UQ 與校準的近期綜述。 | 綜述。 |
| 30 | [Detecting Hallucinations in Large Language Models Using Semantic Entropy](https://www.nature.com/articles/s41586-024-07421-0)（Nature 630 (2024)，2024） | 摘 | 語意熵（多次取樣後依語意分群） | 以 NLI 分群的統計量 | 未查 | 無 | 語意熵可偵測 confabulation（幻覺的一個子類），不需任務特定資料。 | 偵測的是『隨機亂編』這一類；本實驗漏掉的錯（值在頁面上但填錯行）多半是穩定的錯，語意熵類訊號不一定抓得到。 |

### E 錯誤偵測當分流器（含無模型規則）（4 篇）

| # | 文獻（出處，年） | 閱讀 | 訊號 | 判定者 | ≤10B 本機模型 | 成本／人力數字 | 主要結論 | 與本實驗的關係 |
|---|---|---|---|---|---|---|---|---|
| 31 | [MiniCheck: Efficient Fact-Checking of LLMs on Grounding Documents](https://aclanthology.org/2024.emnlp-main.499/)（EMNLP 2024（2024.emnlp-main.499），2024） | 摘 | 主張與證據文件的支持關係 | 小型 fact-checking 模型（NLI 類） | 是：770M | 有：GPT-4 級表現、成本低約 400 倍 | 用 GPT-4 合成資料訓練的小型檢查器可達 GPT-4 級 grounding 檢查。 | 『值在頁面上』的字串比對，下一級就是這種小型 NLI 檢查器；文獻已給出成本數字。 |
| 32 | [Detecting Data Errors: Where Are We and What Needs to Be Done?](https://www.vldb.org/pvldb/vol9/p993-abedjan.pdf)（PVLDB 9(12) 2016，2016） | 部 | 規則、離群值、樣式、重複偵測 | 規則與統計工具（無 LLM） | 不適用 | 有：以工具排序降低人工驗證量（本次未抄具體數字） | 沒有單一工具主導；多工具組合的錯誤涵蓋仍不足；工具執行順序影響人工負擔；合成錯誤會誤導評估。 | 最接近『無模型規則當分流器＋量人工負擔』的資料庫先例；它也已經說過『規則漏掉的錯就一直在』。 |
| 33 | [Snorkel: Rapid Training Data Creation with Weak Supervision](https://arxiv.org/abs/1711.10160)（PVLDB 11(3):269–282, 2017，2017） | 摘 | 使用者寫的 labeling function（啟發式規則） | 規則＋生成模型去雜訊 | 不適用 | 有：免手動標註（文中說法） | 多條準確率未知、彼此相關的啟發式規則，可在沒有標準答案下估計各自準確率並合併。 | 本實驗 D1–D3 三條規則可視為 labeling function；合併成分數就能畫 risk–coverage（見下一步實驗 1）。 |
| 34 | [Collaborative Large and Small Language Models for Accurate and Scalable Data Repair](https://arxiv.org/abs/2606.17582)（arXiv 2606.17582（預印本），2026） | 摘 | LLM 選的修復情境 | SLM 修正、LLM 指導 | 是（有 SLM，尺寸未核對） | 未讀到 | 直接把不確定的模型輸出當修復會引入不可靠修正；以 LLM 選情境、SLM 修正，並用 EM 交替改進。 | 同樣是『表格資料修復』；它的觀察（模型修正本身不可靠）與本實驗『專用解析程式比模型重寫好』同向。 |

### F 人機協作、審核負擔與 automation bias（7 篇）

| # | 文獻（出處，年） | 閱讀 | 訊號 | 判定者 | ≤10B 本機模型 | 成本／人力數字 | 主要結論 | 與本實驗的關係 |
|---|---|---|---|---|---|---|---|---|
| 35 | [Complacency and Bias in Human Use of Automation: An Attentional Integration](https://doi.org/10.1177/0018720810376055)（Human Factors 52(3) 2010（DOI 10.1177/0018720810376055），2010） | 摘 | — | 人 | 不適用 | 無 | 自動化輔助不完美時，automation bias 造成遺漏錯誤（omission）與誤用錯誤（commission）；簡單訓練或指示無法消除；多工負荷下自滿更明顯。 | 『被標為沒問題就不看』正是 omission error 的情境；本實驗 L 臂放過的 12 份有錯報告在真人流程中最可能沒人看。 |
| 36 | [Automation Bias: A Systematic Review of Frequency, Effect Mediators, and Mitigators](https://pmc.ncbi.nlm.nih.gov/articles/PMC3240751/)（JAMIA 19(1):121–127, 2012（PMC3240751），2012） | 部 | — | 人 | 不適用 | 無 | automation bias 普遍存在；讓使用者對決策負責（accountability）可能降低；提高推理過程可見性的證據不一致。 | 『可究責』措辭在這裡有實證依據：讓審核者對判定負責可降低偏誤，但證據不一致。 |
| 37 | [Does the Whole Exceed its Parts? The Effect of AI Explanations on Complementary Team Performance](https://arxiv.org/abs/2006.14779)（CHI 2021（arXiv 2006.14779），2021） | 摘 | AI 建議與解釋 | 人 | 不適用 | 無 | AI 輔助有互補提升，但解釋沒有增加提升；解釋反而提高人接受 AI 建議的機率，不論建議對錯。 | 附『查了什麼』的交件說明可能增加人接受度而不是增加找錯率；要量。 |
| 38 | [To Trust or to Think: Cognitive Forcing Functions Can Reduce Overreliance on AI in AI-assisted Decision-making](https://arxiv.org/abs/2102.09692)（PACM HCI 5(CSCW1) 2021（DOI 10.1145/3449287），2021） | 摘 | AI 建議 | 人 | 不適用 | 無 | cognitive forcing 設計顯著降低過度依賴，但最有效的設計得到最差的主觀評價。 | 若要降低『沒標就不看』，介面設計有已知手段但有使用者負擔代價。 |
| 39 | [Explanations Can Reduce Overreliance on AI Systems During Decision-Making](https://arxiv.org/abs/2212.06823)（PACM HCI 7(CSCW1) 2023（DOI 10.1145/3579605），2023） | 摘 | AI 建議與解釋 | 人 | 不適用 | 無 | 過度依賴在先前研究中不因解釋而降低；作者主張人會依成本效益策略性決定是否細看。 | 把『細看的成本』降低（例如直接附頁面片段）可能比宣稱判定器可靠更能讓人去看。 |
| 40 | [Large Language Models Help Humans Verify Truthfulness – Except When They Are Convincingly Wrong](https://aclanthology.org/2024.naacl-long.81/)（NAACL 2024（2024.naacl-long.81），2024） | 摘 | LLM 解釋 | 人 | 未查 | 有：讀 LLM 解釋比用搜尋引擎更有效率、正確率相近 | 解釋錯時人過度依賴；對比式解釋可緩解但未顯著勝過搜尋引擎。 | 人看修復後報告時，可能被『看起來有出處』的寫法說服。 |
| 41 | [Language Models Learn to Mislead Humans via RLHF](https://arxiv.org/abs/2409.12822)（arXiv 2409.12822（本次未查到正式出處頁），2024） | 摘 | — | 人（限時 3–10 分鐘） | 未查 | 有：人類假陽性率在 QuALITY 增 24.1%、APPS 增 18.3% | RLHF 讓模型更會說服人但沒有更正確；探針類偵測無法泛化到非刻意的誤導。 | 被『退回重寫』的行，若模型學會讓判定器通過，人類審核也可能更難看出錯（本實驗沒有訓練，只有推論，風險較低但同方向）。 |

### G agent 軌跡失敗偵測與 runtime 執行期規則（6 篇）

| # | 文獻（出處，年） | 閱讀 | 訊號 | 判定者 | ≤10B 本機模型 | 成本／人力數字 | 主要結論 | 與本實驗的關係 |
|---|---|---|---|---|---|---|---|---|
| 42 | [Why Do Multi-Agent LLM Systems Fail?](https://arxiv.org/abs/2503.13657)（arXiv 2503.13657 v3（本次未查到正式出處頁），2025） | 摘 | 執行軌跡 | 人工標註（κ=0.88）＋LLM-as-judge | 有 Qwen2.5／CodeLlama（尺寸本次未核對） | 無 | 14 種失敗模式分三類，其中一類就是『任務驗證』失敗。 | 『驗證』被列為主要失敗類別；本實驗的判定器正是驗證步驟的一個具體實作。 |
| 43 | [Which Agent Causes Task Failures and When? On Automated Failure Attribution of LLM Multi-Agent Systems](https://arxiv.org/abs/2505.00212)（arXiv 2505.00212（作者標 camera-ready；正式出處本次未核對），2025） | 摘 | 失敗紀錄 | LLM | 未查 | 無 | 最佳方法歸因到 agent 53.5%、到步驟只有 14.2%；部分方法低於隨機。 | 用模型事後歸因錯在哪一步仍很弱；本實驗的無模型判定器是定位到『行』，難度低得多但也窄得多。 |
| 44 | [AgentSpec: Customizable Runtime Enforcement for Safe and Reliable LLM Agents](https://arxiv.org/abs/2503.18666)（ICSE 2026（arXiv 2503.18666），2026） | 摘 | agent 的動作與狀態 | 使用者寫的規則（觸發條件、謂詞、執行動作） | 未查 | 有：額外開銷為毫秒級 | 規則式 DSL 在程式 agent 中攔下 90% 以上不安全執行。 | 『規則判定、不用模型』在 agent 安全領域已有成熟實作；但它量的是攔截率，不是攔下後的修復品質或放行者殘餘風險。 |
| 45 | [The Verifier Tax: Horizon Dependent Safety Success Tradeoffs in Tool Using LLM Agents](https://arxiv.org/abs/2603.19328)（arXiv 2603.19328（預印本），2026） | 部 | 工具呼叫是否違反政策 | 政策中介層 | 是：GLM-4-9B | 有：攔截可達 94% 不合規動作；攔截後恢復率約 21% 到接近 0% | 攔得住不等於做得到：安全成功率在多數設定低於 5%；runtime 檢查讓對話長度與運算成本上升。 | 與本實驗方向相反的最直接證據：小模型被擋下後很少恢復。本實驗 L 臂在退回後有改善，差別可能在於退回時附了頁面片段且其餘行鎖住。 |
| 46 | [VReAct: Verification as an Architectural Layer for LLM Agents: A V-Model Approach](https://arxiv.org/abs/2609.31937)（arXiv 2609.31937（預印本），2026） | 摘 | 各規格層級的驗證器結果 | 專屬驗證器＋確定性控制器 | 未查 | 無 | ReAct 迴圈內沒有元件能拒絕輸出；仿軟體工程 V 模型，每層配驗證器，由確定性控制器執行判定。 | 『確定性控制器執行判定』與本實驗『判定器不用模型、修復範圍由規則鎖定』同一路線。 |
| 47 | [AgentForesight: Online Auditing for Early Failure Prediction in Multi-Agent Systems](https://arxiv.org/abs/2605.08715)（arXiv 2605.08715（預印本），2026） | 摘 | 軌跡前綴 | 7B 線上稽核模型（RL 訓練）；標籤由多個 LLM 評審共識 | 是：7B | 未讀到 | 把事後失敗歸因改成線上稽核：每一步決定繼續或警報。 | 線上分流的小模型先例；判定由模型做，標籤也由模型做。 |

### H 程式碼領域：測試當閘門、審查分流、驗證器假陽性（7 篇）

| # | 文獻（出處，年） | 閱讀 | 訊號 | 判定者 | ≤10B 本機模型 | 成本／人力數字 | 主要結論 | 與本實驗的關係 |
|---|---|---|---|---|---|---|---|---|
| 48 | [Is the Cure Worse Than the Disease? Overfitting in Automated Program Repair](http://people.cs.umass.edu/~brun/pubs/pubs/Smith15fse.pdf)（ESEC/FSE 2015（DOI 10.1145/2786805.2786825），2015） | 部 | 修復用測試套件 | 測試（規則） | 不適用 | 無 | 用同一套測試修與驗會過擬合；修補品質與修復測試套件的覆蓋成正比；對已通過大部分測試的程式，工具破壞與修好的可能性相當。 | 本實驗『判定器漏掉的錯在修復後仍在』的程式碼版本，2015 年已有系統性量測；結論方向相同。 |
| 49 | [An Analysis of Patch Plausibility and Correctness for Generate-and-Validate Patch Generation Systems](http://people.csail.mit.edu/rinard/paper/issta15.pdf)（ISSTA 2015（DOI 10.1145/2771783.2771791），2015） | 部 | 驗收測試 | 測試（規則） | 不適用 | 無 | 多數『通過測試』的修補不正確：GenProg 2/105、RSRepair 2/24、AE 3/105 正確；部分驗收測試只檢查結束碼 0；只會刪碼的 Kali 表現相當。 | 判定器越弱，『通過』與『正確』差距越大；本實驗 D3 只查值字串在不在頁面上，是弱代理。 |
| 50 | [A Large-Scale Empirical Study of Just-in-Time Quality Assurance](https://doi.org/10.1109/TSE.2012.70)（IEEE TSE 39(6) 2013（DOI 10.1109/TSE.2012.70），2013） | 摘 | 程式變更的度量（大小、擴散、歷史等） | 邏輯迴歸模型（非 LLM） | 不適用 | 有：用 20% 的審查工作量找到 35% 的缺陷誘發變更 | 變更層級的風險模型可把審查資源集中在少數變更。 | 『審查量 vs 抓到多少錯』的 effort-aware 曲線是軟體工程裡 risk–coverage 的對應；本實驗的『人要看的量降到一半以下』應以這種曲線報告。 |
| 51 | [Is Your Code Generated by ChatGPT Really Correct? Rigorous Evaluation of Large Language Models for Code Generation](https://arxiv.org/abs/2305.01210)（arXiv 2305.01210（本次未查到正式出處頁），2023） | 摘 | 測試案例 | 測試（規則）＋LLM／變異生成測試輸入 | 未查 | 無 | 把 HumanEval 測試擴充 80 倍後，pass@k 下降最多 19.3–28.9%。 | 測試不足的閘門會放過大量錯誤；本實驗 repo 內 suitemutate 的致死率量測是同一想法。 |
| 52 | [The Limits of Inference Scaling Through Resampling](https://arxiv.org/abs/2411.17501)（arXiv 2411.17501（本次未查到正式出處頁），2024） | 部 | 單元測試 | 測試（規則） | 未查 | 有：最佳重抽次數常少於 10 次 | 驗證器有假陽性時，重抽到通過為止無法降低假陽性機率，因此準確率有上限；模型單次正確率與假陽性率強相關；假陽性解也常有風格問題。 | 與結論 (i) 最直接相關：『修到通過為止』會把剩下的錯集中在判定器的盲點。 |
| 53 | [Verifier Errors in RLVR: Reward Hacking, Limits of Feedback, and Selective Control](https://arxiv.org/abs/2609.35677)（arXiv 2609.35677（預印本），2026） | 摘 | 可驗證獎勵 | 不完美驗證器＋部分稽核 | 未查 | 無 | 訓練期可觀察的資訊一般不足以偵測或辨識『被接受的錯誤』；加入部分稽核的正確性回饋可做到選擇性控制。 | 『accepted errors』只靠判定器自己看不見，必須有獨立稽核樣本；本實驗事後人工檢查正是這個角色。 |
| 54 | [OpenCodeReview: Determinism over Non-Determinism for Cost-Effective Code Review](https://arxiv.org/abs/2608.09290)（arXiv 2608.09290（預印本），2026） | 摘 | PR 差異與檔案 | 多層規則決定審哪些檔與準則，再由 LLM 審 | 未查 | 未讀到 | LLM 審查的不確定性與幻覺評論會造成人工複核成本；在分派、工具與檔案層級注入確定性。 | 『規則分派、模型只做被分派的部分』與本實驗『規則標行、模型只改被標的行』結構相同。 |

### I 選擇效應與代理指標被最佳化（Goodhart 類）（4 篇）

| # | 文獻（出處，年） | 閱讀 | 訊號 | 判定者 | ≤10B 本機模型 | 成本／人力數字 | 主要結論 | 與本實驗的關係 |
|---|---|---|---|---|---|---|---|---|
| 55 | [Large Language Models Cannot Self-Correct Reasoning Yet](https://arxiv.org/abs/2310.01798)（ICLR 2024（arXiv 2310.01798），2024） | 摘 | 模型自身 | LLM 自評 | 未查 | 無 | 沒有外部回饋時 LLM 難以自我修正推理，有時修正後更差。 | 本實驗的修復有外部回饋（頁面片段＋被標位置），文獻預期這種條件下修正才有效。 |
| 56 | [When Can LLMs Actually Correct Their Own Mistakes? A Critical Survey of Self-Correction of LLMs](https://aclanthology.org/2024.tacl-1.78/)（TACL 2024（2024.tacl-1.78），2024） | 摘 | 依各文而定（綜述） | 依各文而定 | 綜述未特別區分 | 無 | 先前研究常高估自我修正；用提示 LLM 自己回饋的成功例子只出現在特別適合的任務；有可靠外部回饋時自我修正有效；大規模微調可讓自我修正成立。 | 綜述。本實驗屬於『可靠外部回饋』類，結果方向符合文獻預期——這也意味『修復有效』本身不是新發現。 |
| 57 | [Scaling Laws for Reward Model Overoptimization](https://arxiv.org/abs/2210.10760)（ICML 2023（arXiv 2210.10760），2023） | 摘 | 代理獎勵模型 | 學習而得的獎勵模型 | 未查 | 無 | 對不完美代理過度最佳化會傷害真實表現（Goodhart）；RL 與 best-of-n 的關係形式不同，係數隨獎勵模型參數平滑變化。 | 『被判定器標的行改到不被標』就是對判定器這個代理做一次最佳化；放過者中有錯比例上升是 Goodhart 類現象的一個實例。 |
| 58 | [Performative Prediction](https://arxiv.org/abs/2002.06673)（ICML 2020（arXiv 2002.06673），2020） | 摘 | — | — | 不適用 | 無 | 預測會影響其目標時，忽略這點會表現為分布偏移。 | 判定器的輸出決定了誰被修，修完後判定器再看的已是不同母體；修復前的校準不能直接搬到修復後。 |

## 3. 對我們結果的直接質疑

### 3.1 誰已經說過同樣的事

| 我們的觀察 | 已經說過的文獻 | 質疑 |
|---|---|---|
| 判定器漏掉的錯在修復後仍在 | Smith 2015、Qi 2015（通過測試≠正確）；Stroebl 2024（重抽無法降低驗證器假陽性）；Moya 2026（accepted errors 只靠判定器看不見）；Abedjan 2016（規則工具組合的錯誤涵蓋仍不足） | 這是預期結果，不是發現。可以報，但不能當貢獻。 |
| 判定器能把人要看的量降到一半以下 | Kamei 2013（effort-aware 審查）；Abedjan 2016（工具排序降低人工驗證量）；Gui 2024、Jin 2023（只放行被選出者，並控制被選出者中的錯誤比例） | 「降到一半以下」沒有附殘餘風險上界；conformal 類工作會要求在指定錯誤率下報 coverage。我們只有單一操作點。 |
| 退回時附頁面片段的修復有效（L 優於 S、R） | Huang 2024、Kamoi 2024：有可靠外部回饋時自我修正才有效；RARR、CRITIC（PR #120 已查） | 方向符合文獻；新的是「無模型判定＋行鎖定＋預註冊對照」這組條件，不是「修復有效」本身。 |
| 專用解析程式比模型重寫好 | LasRepair 2026（模型修正本身不可靠）；Verifier Tax 2026（小模型被擋後很少恢復）；PR #120 已指出的任務族特性 | 這是本任務族（結構化表格、來源頁可解析）的性質，不能外推到無法寫解析器的任務。 |
| 便宜的外部比對可當分流訊號 | Chen 2026、MiniCheck 2024、QUIP-Score／CAMS（PR #120） | D3 只比字串、不比位置，是比 entailment 更弱的代理；Qi 2015 的弱代理問題直接適用。 |

### 3.2 誰的結果和我們相反或會削弱我們的說法

1. **Verifier Tax 2026**：同為 ≤10B 開源模型，執行期攔截後恢復率約 21% 到接近 0%，安全成功率多低於 5%。與本實驗 L 臂退回後改善相反。可能原因（未驗證）：τ-bench 是多輪對話、需要重新規劃；本實驗只要求改被標的行並附證據片段。在找出原因前，不能把「退回重寫有效」講成小模型的一般性質。
2. **automation bias 文獻（Parasuraman 2010、Goddard 2012、Bansal 2021、Si 2024）**：「人只看被標的」假設人看了就找得到錯、沒標的就沒錯。文獻一致指出人會遺漏、會因為附了說明而更容易接受。正式批 L 臂放行的 130 份裡有 12 份有錯，在真人流程中最可能沒人看。「審核量降到一半以下」不等於「同樣的錯誤率下審核量減半」。
3. **Wen 2024（U-Sophistry）**：經 RLHF 的模型讓限時人類評估者的假陽性率上升 18–24%。本實驗沒有訓練，但「改到判定器不標」與「改到看起來對」是同一類壓力；修復後的行可能更難被人看出錯。
4. **Cherian 2024、Chen 2026**：marginal 的錯誤率控制在特定主題或分布偏移下不成立。本實驗的錯集中在少數文件與欄位，整體比例不能代表各類報告的風險。
5. **Wang 2026、Mohandas 2026**：沒有校準程序的門檻不能控制被接受者錯誤率。本實驗的判定器沒有門檻可調，因此也沒有任何錯誤率上界可講；文件中只能寫「在這兩批中觀察到」。
6. **R 對照不是純隨機**（PR #120 已指出：固定保留空白行）。在 risk–coverage 比較中，S 與 R 的 coverage 和 L 不同，三臂的 selective risk 不能直接並排。

## 4. 下一步實驗（最多三個）

### 實驗 1：無模型規則分流器的 risk–coverage 與 AUGRC，在相同 coverage 下比較修復前後

- **問題**：把 D1–D3 的觸發數與種類合成一個無模型分數，c0 與 L 在相同 coverage 下的 selective risk 差多少？修復帶來的改善有多少只是 coverage 移動？
- **文獻為什麼還沒回答**：risk–coverage 與 AUGRC 只用在模型分數上；規則分流器沒有人畫過；修復前後同一判定器的比較沒有人在相同 coverage 下做。
- **資料與對照**：正式批與複製批既有的 c0、S、R、L 最終輸出、判定器旗標、事後人工行層級標註（正式 2462 行、複製 2680 行已填可判行）。分數規則與聚合方式**先在正式批寫死並提交**，複製批只套用不改（樣本外）。對照：c0 vs L vs S vs R，以及「隨機排序」與「依空白行數排序」兩條基線曲線。報 AUGRC、在 coverage＝50%／70%／80% 的 selective risk 與 bootstrap 區間。另以複製批為校準集、對「放行中錯誤率 ≤ α」做一次有限樣本門檻挑選，報實際 coverage（只是示範，可交換性在修復前後不成立，必須寫明）。
- **最可能的結果**：在低 coverage 段 L 與 c0 差距小（兩者都只放行判定器看起來乾淨的報告）；在高 coverage 段 L 較好，因為總錯誤較少。也可能出現「L 的曲線在某段不如 c0」。
- **為什麼仍有價值**：把「降到一半以下」改寫成可查核的曲線與區間，並把修復效果與 coverage 移動分開；這是第 1.2 節缺口 1 與 2 的直接填補，且不需要新推論。
- **成本**：GPU 0。人力約 2–3 人日（寫分數規則、腳本、報告）；標註已存在。

### 實驗 2：補一條「位置一致」的無模型規則，預註冊檢驗殘餘風險

- **問題**：判定器漏掉的錯（正式 20 行、複製 19 行）有多少是「值在頁面上、但不是這一列／這一欄」？補一條只看頁面結構位置的規則（例如值必須出現在與該列主鍵同一個表格列中），放行中的錯誤率能降多少、誤標增加多少？
- **文獻為什麼還沒回答**：grounding 檢查文獻多用 NLI 或 LLM（MiniCheck、Chen 2026）；逐字比對類（QUIP、CAMS）只查有沒有出現，不查位置；沒有人對 agent 自己抓的頁面做無模型的位置一致檢查並量修復後殘餘風險。
- **資料與對照**：先在既有 39 條漏網錯行上做錯誤類型分類（描述性，不算證據）；規則定稿、預註冊後，**新跑一批**（與複製批同規模，約 80 組）：L（原判定器）vs L+（原判定器＋位置規則）vs E-b（被標行由專用解析程式替換），S 保留為下限。主指標：每組整份全對差；次指標：放行中錯誤率與需人看的份數。
- **最可能的結果**：漏網錯行減少一部分，但新規則會在合併儲存格、多表格頁面誤標；整份全對的改善可能小且不顯著。E-b 很可能仍優於 L 與 L+。
- **為什麼仍有價值**：即使不顯著，也能回答「判定器盲點能不能用無模型規則補」以及代價是多少誤標；這直接決定產品的 Stop 檢查要不要加這一條。E-b 的預註冊結果可把事後分析升級成事前檢驗。
- **成本**：GPU：一批約 80 組 × 3–4 臂的本機 9B 推論；repo 中查不到既有批次的 GPU 時數，以複製批實際耗時為單位估算（約一批）。人力：約 3–5 人日（規則、預註冊、事後人工抽查約 300–500 行）。

### 實驗 3：「判定器說沒問題」對真人審核找錯率的影響

- **問題**：給審核者看判定器的旗標時，他們在沒標的報告中找到錯的比例，比不給旗標時低多少？
- **文獻為什麼還沒回答**：automation bias 研究在臨床決策支援、圖像與文字分類、事實查核上有大量證據，但沒有讀到針對「agent 整理的表格＋無模型判定器旗標＋附頁面片段」的研究；本實驗的審核量數字全部假設人看了就找得到、沒標就沒錯。
- **資料與對照**：從既有 L 臂輸出抽 40 份報告（含已知放行中有錯的 12 份與已知被標的若干份），受試者內設計：同一人分兩次看不同報告集，一次附旗標、一次不附；可加第三條件「附旗標＋強制在每一份逐行打勾」（cognitive forcing，Buçinca 2021）。主指標：沒標報告中錯行的找到率；次指標：每份所用時間。
- **最可能的結果**：附旗標時，沒標報告的找錯率下降、時間縮短；強制逐行打勾能部分拉回、但時間增加。
- **為什麼仍有價值**：把「審核量降到一半以下」換成「在真人會漏看的前提下，最終殘餘錯誤率是多少」，這才是交件給人時可講的數字；也直接回答 CLAUDE.md 的產品原則中「交件附查了什麼」會不會讓人更不看。
- **成本**：GPU 0。人力：6–10 位受試者 × 約 1 小時，設計與分析約 3–4 人日；需處理受試者同意。

## 5. 不值得做的方向

| 方向 | 理由 |
|---|---|
| 自建新的 conformal／風險控制理論 | 2024–2026 已有大量統計學者在做（Mohri、Cherian、Gui、Jin、Wang、Mohandas）；我們沒有比較優勢，只需套用。 |
| 訓練學習式延後器或分流模型 | 需要上千筆正誤標註（Kapoor 2024 的量級）與訓練；違反「判定器不用模型」的設定，且 L2D 理論已成熟。 |
| 改用 LLM 當判定器 | LLM 判定、自評、多模型合作已有大量工作（Feng 2024、SelfCheckGPT、Who&When）；也與本實驗的可查核性前提衝突。 |
| 只報單一操作點的「審核量減半」 | Traub 2024 已指出單點與 AURC 類彙總會誤導排名；不畫曲線就無法和任何文獻比較。 |
| 重抽或多輪重寫到判定器全過為止 | Stroebl 2024 已給出上限：重抽不降低判定器假陽性，剩下的錯只會更集中在盲點。 |
| 多 agent 失敗歸因 | Who&When 2025 最佳步驟層級準確率 14.2%；問題不同且難度高，與本實驗的行層級判定無直接關係。 |
| 宣稱可取代人工審核 | automation bias 文獻與本實驗放行中仍有錯的數字都不支持；只能說「在這兩批中，判定器把需人看的份數從 66 降到 26（正式）、76 降到 27（複製），代價是放行中有錯的份數從 4 增到 12、1 增到 8」。 |

## 6. 不確定與沒查到的事

1. **本次 58 篇中 38 篇只讀摘要**（JSON 的 `read_level` 欄），其中多數的模型尺寸、成本數字與作者限制未核對，表中寫「未查」「未讀到」。這些不能拿來當細節證據。
2. **正式出處**：以 arXiv 頁面的 journal-ref／comment 欄、ACL Anthology、期刊頁為準；Traub 2024、Mohri 2024、Gui 2024、Montreuil 2024、Chuang 2025、Wen 2024（U-Sophistry）、EvalPlus、Stroebl 2024、Who&When、MAST 在本次只確認到 arXiv，正式會議或期刊**查不到**（不代表沒有）。
3. **OpenReview、ACM DL、IEEE Xplore**：本次環境中多數條目回傳 challenge 或 403，改讀 arXiv 或作者頁 PDF；凡無法打開的正式頁面都沒有拿來當來源。
4. **2025–2026 的預印本**（Verifier Tax、VReAct、AgentForesight、LasRepair、OpenCodeReview、Moya、Wang、Chen、Rehman）皆未經同儕審查，第 3.2 節最強的反面證據（Verifier Tax）就是其中之一。
5. **「查不到同時是規則判定且報 risk–coverage 的工作」只是對本次讀到的文獻成立**，不是對整個領域的窮舉。可能遺漏的方向：資料庫的 data cleaning 評估（如 Raha、HoloClean 系列，本次只下載未讀）、表格抽取（table extraction）的信心分流、醫療影像的 triage 研究。
6. **(i) 的名稱**：SCER、selective risk、accepted errors 都是本次在原文中讀到的用語；但沒有讀到任何一篇把「修復後同一判定器再分流的放行錯誤率上升」當成具名現象討論，所以本文件只說「可用既有概念描述」。
7. **GPU 成本**：repo 結論檔中沒有記錄各批 GPU 時數，第 4 節以「一批複製批」為單位，沒有給小時數。
8. **PR #120 已查的 13 篇**（RARR、CRITIC、ProvenanceGuard、AtomCite、QUIP-Score、CAMS 等）本文件只引用其既有查證，不計入 58 篇、也沒有重新打開。
