# 正式批 S 與 L token 差來源描述（不做檢定）

- 範圍：正式批 16 個 run root；S（實作目錄 TB）、L、R 各 156 cells。腳本只讀 `cell.json`、`round.json` 與修復回合 session JSONL。
- 性質：只給描述統計；不做檢定、不估計因果、不改變正式批結論。
- 遮蔽：本文不含候選值、答案、實體名、頁名、URL 或任何 run-root 路徑；工具行為只列工具種類與計數。

## 1. `used_tokens_total` 是否包含 c0

程式依據：

- token 公式：`ops/d2/expT_feedback.py:1658-1667` 的 `usage_total_tokens`＝`input + cache_creation_input_tokens + cache_read_input_tokens + output`。
- S（TB）走一般 flag-triggered 路徑：`ops/d2/run_expT.py:1328` 先把 `used_tokens` 設成 c0 usage；`1501-1504` 每個修復回合把該回合 usage 加進去；`1577-1604` 的 `total_usage` 也是 c0 與 extra 合併；`1622` 寫入 `used_tokens_total`。
- L／R 走 local-repair 路徑：`ops/d2/run_expT.py:1726` 先把 `used_tokens` 設成 c0 usage；`1906-1909` 每個修復回合把該回合 usage 加進去；`2005-2041` 的 `total_usage` 也是 c0 與 extra 合併；`2027` 寫入 `used_tokens_total`。

對正式批逐格機械核對：`used_tokens_total == usage_total(c0_usage) + Σ usage_total(round agent usage)`，且 `usage_total(extra_usage) == Σ usage_total(round agent usage)`。

| 臂 | cells | c0＋回合算式相符 | extra＝回合合計相符 | mean c0 tokens |
|---|---:|---:|---:|---:|
| S(TB) | 156 | 156/156 | 156/156 | 893442.49 |
| L | 156 | 156/156 | 156/156 | 893442.49 |
| R | 156 | 156/156 | 156/156 | 893442.49 |

三臂同格共用同一份 c0，mean c0 也完全相同；因此下面 S−L 的 `used_tokens_total` 均值差，算術上等於修復回合 extra tokens 的均值差。

## 2. 總量：差額全部在修復回合 extra

| 臂 | mean used_tokens_total | mean c0 | mean extra | median extra | extra>0 cells | conditional extra mean（extra>0） | conditional extra median | max extra |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| S(TB) | 990954.67 | 893442.49 | 97512.19 | 0.00 | 19/156 | 800626.37 | 562541.00 | 3358232 |
| L | 907969.15 | 893442.49 | 14526.66 | 0.00 | 57/156 | 39757.18 | 29805.00 | 280057 |

S−L mean used diff = **82985.53**；S−L mean extra diff = **82985.53**。兩者相同，因為 c0 完全抵消。

## 3. 每格修復回合數分佈

| 臂 | rounds_run=0 | 1 | 2 | mean rounds/cell | median | 有修復回合 cells |
|---|---:|---:|---:|---:|---:|---:|
| S(TB) | 137 | 8 | 11 | 0.19 | 0.00 | 19/156 |
| L | 99 | 35 | 22 | 0.51 | 0.00 | 57/156 |

停止原因分佈（只列計數）：

| 臂 | stop_no_flags | stop_max_rounds | stop_token_budget | 其他 |
|---|---:|---:|---:|---:|
| S(TB) | 140 | 10 | 6 | 0 |
| L | 128 | 17 | 11 | 0 |

## 4. 每回合 token：S 回合較少，但每回合大很多

| 臂 | rounds | mean tokens/round | median | p25 | p75 | p90 | min | max |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| S(TB) | 30 | 507063.37 | 388257.50 | 116020.75 | 523379.50 | 603367.00 | 9660.00 | 3358232.00 |
| L | 79 | 28685.56 | 19084.00 | 13301.00 | 29974.00 | 40531.60 | 5994.00 | 250252.00 |

按回合序號：

| 臂 | round | rounds | mean tokens | median tokens | mean input | mean output | mean `usage.calls` |
|---|---:|---:|---:|---:|---:|---:|---:|
| S(TB) | 1 | 19 | 580541.11 | 336614.00 | 576449.16 | 4091.95 | 26.16 |
| S(TB) | 2 | 11 | 380147.27 | 413900.00 | 376002.45 | 4144.82 | 27.82 |
| L | 1 | 57 | 25746.53 | 19445.00 | 24147.72 | 1598.81 | 3.72 |
| L | 2 | 22 | 36300.32 | 18676.00 | 34686.82 | 1613.50 | 5.14 |

全回合 input/output 合計形狀：

| 臂 | mean input/round | median input | mean output/round | median output | input／(input+output)（合計） | cache 欄位 |
|---|---:|---:|---:|---:|---:|---|
| S(TB) | 502952.03 | 383718.00 | 4111.33 | 3757.00 | 0.991892 | 各回合 cache_creation+cache_read 合計皆為 0 |
| L | 27082.66 | 17984.00 | 1602.90 | 1308.00 | 0.944122 | 各回合 cache_creation+cache_read 合計皆為 0 |

每回合 token 分佈桶：

| 臂 | 0 | 1-9999 | 10k-49k | 50k-99k | 100k-499k | 500k-999k | >=1M |
|---|---:|---:|---:|---:|---:|---:|---:|
| S(TB) | 0 | 1 | 3 | 2 | 14 | 8 | 2 |
| L | 0 | 11 | 61 | 4 | 3 | 0 | 0 |

每格 extra token 分佈桶：

| 臂 | 0 | 1-9999 | 10k-49k | 50k-99k | 100k-499k | 500k-999k | >=1M |
|---|---:|---:|---:|---:|---:|---:|---:|
| S(TB) | 137 | 0 | 1 | 1 | 6 | 7 | 4 |
| L | 99 | 7 | 40 | 6 | 4 | 0 | 0 |

## 5. 回合中的工具呼叫與是否重新抓頁

以下 tool 計數取自 session JSONL 的 assistant `toolCall` 項；`usage.calls` 是 runner 記錄的模型 API 呼叫數，兩者不是同一個量。

| 臂 | rounds | mean `usage.calls` | median | mean tool calls | median | mean bash | mean read | mean edit | mean write |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| S(TB) | 30 | 26.77 | 23.50 | 25.90 | 22.50 | 22.07 | 2.90 | 0.87 | 0.07 |
| L | 79 | 4.11 | 3.00 | 3.11 | 2.00 | 1.08 | 1.11 | 0.87 | 0.05 |

bash 的第一個 shell token 總計（括號內是平均每修復回合）；`other` 是其他 shell 入口或 shell 關鍵字，不列名：

| 臂 | find | cat | ls | grep | curl | wget | python3 | other |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| S(TB) | 171（5.70） | 156（5.20） | 137（4.57） | 77（2.57） | 64（2.13） | 6（0.20） | 10（0.33） | 41（1.37） |
| L | 30（0.38） | 9（0.11） | 32（0.41） | 3（0.04） | 5（0.06） | 0（0.00） | 0（0.00） | 6（0.08） |

curl/wget 是另外用整段 bash 指令字串做 token 包含判斷；所以含 composite command 時會比「第一個 shell token」多。`non-error` 只表示工具結果沒有被標成 error，不證明抓到可用頁面或內容正確。

| 臂 | rounds | 任一 curl/wget 的 rounds | 含 curl 的 bash calls | 含 wget 的 bash calls | curl non-error/error | wget non-error/error |
|---|---:|---:|---:|---:|---:|---:|
| S(TB) | 30 | 10/30 | 71 | 10 | 66/5 | 9/1 |
| L | 79 | 1/79 | 5 | 0 | 3/2 | 0/0 |

harness 的 `round_fetch_count` 與工具紀錄要分開讀：L 的 79 個修復回合中 78 個是 0、1 個是 5；S(TB) 的 30 個修復回合全是 null。null 的原因是 TB 在 `ops/d2/run_expT.py:1520-1522` 用 `compute_blank_flags`，post flags 本來就不查紀錄；`1537` 把不存在的 `round_fetch_count` 複製成 null。因此 S 的 null **不是沒有重新抓頁的證據**；是否嘗試抓頁只能看上表的工具行為計數。

按「該回合是否任一 curl/wget」分層的 round tokens（只描述，不檢定）：

| 臂 | curl/wget | rounds | mean tokens | median tokens | max |
|---|---|---:|---:|---:|---:|
| S(TB) | 有 | 10 | 582159.40 | 409989.50 | 2847993 |
| S(TB) | 無 | 20 | 469515.35 | 388257.50 | 3358232 |
| L | 有 | 1 | 66753.00 | 66753.00 | 66753 |
| L | 無 | 78 | 28197.51 | 19073.50 | 250252 |

## 6. 送回行數

初始送回行數取 `cell.json:sent_back_count`；S(TB) 只送回空白行，L 送回判定器旗標行。分佈桶固定為 0／1-5／6-10／11-15／16-20。

| 臂 | mean initial sent/cell | median | sent>0 cells | conditional mean（sent>0） | conditional median | 分佈 |
|---|---:|---:|---:|---:|---:|---|
| S(TB) | 1.30 | 0.00 | 20/156 | 10.15 | 11.50 | 0:136、1-5:9、6-10:1、11-15:1、16-20:9 |
| L | 4.92 | 0.00 | 66/156 | 11.62 | 15.00 | 0:90、1-5:23、6-10:6、11-15:5、16-20:32 |

逐回合 trigger 行數（每一輪實際送回的行數）：

| 臂 | rounds | mean trigger lines | median | p25 | p75 | p90 | 分佈 |
|---|---:|---:|---:|---:|---:|---:|---|
| S(TB) | 30 | 9.63 | 9.00 | 1.00 | 17.75 | 20.00 | 0:0、1-5:14、6-10:2、11-15:1、16-20:13 |
| L | 79 | 11.66 | 15.00 | 3.50 | 19.00 | 20.00 | 0:0、1-5:26、6-10:9、11-15:6、16-20:38 |

## 7. 描述性歸納

1. S 比 L 多的約 8.3 萬 mean tokens，算術上全部在 c0 之後的修復回合；c0 兩臂相同。
2. S 進修復回合的 cells 較少（19/156 vs L 57/156），但一旦有回合，conditional mean extra 約 800,626 tokens、median 562,541；L 對應是 39,757／29,805。
3. S 每回合的 token 主要是 input：input／(input+output) 合計約 0.991892；每回合平均 26.77 次 `usage.calls`、25.90 次工具呼叫，其中 bash 平均 22.07 次。L 每回合平均 4.11 次 `usage.calls`、3.11 次工具呼叫，其中 bash 平均 1.08 次。
4. S 回合確實更常出現 curl/wget（10/30 rounds vs L 1/79 rounds），但沒有 curl/wget 的 20 個 S rounds 仍有 mean 469,515 tokens／median 388,258；所以「重新抓頁」不是全部差額的充分描述。更完整的描述是：S 回合反覆做大量 shell 檢索／讀取（find、cat、ls、grep 與部分 curl/wget），並伴隨多次模型呼叫；input tokens 是這些回合的主要組成。
5. 差額也不是因為 S 送回更多行：有送回時，S 初始送回 conditional mean 10.15 行、L 11.62 行；逐回合 trigger mean 分別是 9.63／11.66 行。
6. 以上全是描述統計；不把工具行為當成品質、正確性或因果證據。
