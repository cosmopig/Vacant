# pilot W 補充 02 結果：四個模型的門檻批（純描述）

> 純描述，不改 pilot W 任何判定、不開主批。預註冊：`PREREG_PILOT_W_ADDENDUM_02_API_GATE.md`（`a908ad263`）。對照固定答法「一律判不影響」＝40/72＝0.556。

## 資格規則下的結果

| 模型 | 規則 | 合計 | affects | does_not_affect | 無法解析（份） | cannot_tell | 資格 |
|---|---|---|---|---|---|---|---|
| 9B（LM Studio） | 原規則 | 0/72＝0.000 | 0/32 | 0/40 | 72 | 0 | 不符 |
| 9B（LM Studio） | 容忍（補充 01） | 28/72＝0.389 | 10/32 | 18/40 | 0 | 12 | 不符 |
| 27B（LM Studio） | 原規則 | 44/72＝0.611 | 20/32 | 24/40 | 0 | 0 | 不符 |
| 27B（LM Studio） | 容忍（補充 01） | 44/72＝0.611 | 20/32 | 24/40 | 0 | 0 | 不符 |
| gemma-4-26b-a4b（gputw） | 原規則 | 8/72＝0.111 | 1/32 | 7/40 | 51 | 0 | 不符 |
| gemma-4-26b-a4b（gputw） | 容忍（補充 01） | 8/72＝0.111 | 1/32 | 7/40 | 51 | 0 | 不符 |
| Claude Haiku 5.5 | 原規則 | 42/72＝0.583 | 19/32 | 23/40 | 2 | 4 | 不符 |
| Claude Haiku 5.5 | 容忍（補充 01） | 42/72＝0.583 | 19/32 | 23/40 | 2 | 4 | 不符 |

- 四個模型在兩套規則下都不符資格。
- gemma-4-26b：72 份中 51 份把判斷直接寫成字串（`"W-RULING-…": "does_not_affect"`），少了 `{"relevance": …}` 這一層，原規則與補充 01 都算無法解析；本補充不另放寬。
- Haiku：第二判分實作照 X2 要求整數種子，Haiku 的 API 沒有 seed 參數，score2 拒算；上表 Haiku 只有主實作的數字。gemma-4-26b 兩套判分逐份 72/72 一致；9B、27B 見補充 01。

## 按裁決類型（原規則；格式：判對/份數，w＝判錯，c＝cannot_tell，u＝無法解析）

### 原規則

| 裁決類型｜gold | 9B（LM Studio） | 27B（LM Studio） | gemma-4-26b-a4b（gputw） | Claude Haiku 5.5 |
|---|---|---|---|---|
| other_disqualification ｜ affects_this_result | 0/15 w0 c0 u15 | 8/15 w7 c0 u0 | 0/15 w5 c0 u10 | 6/15 w9 c0 u0 |
| other_disqualification ｜ does_not_affect | 0/17 w0 c0 u17 | 14/17 w3 c0 u0 | 3/17 w0 c0 u14 | 14/17 w0 c2 u1 |
| other_relegation ｜ affects_this_result | 0/4 w0 c0 u4 | 2/4 w2 c0 u0 | 0/4 w2 c0 u2 | 2/4 w2 c0 u0 |
| other_relegation ｜ does_not_affect | 0/8 w0 c0 u8 | 5/8 w3 c0 u0 | 3/8 w0 c0 u5 | 6/8 w0 c1 u1 |
| other_time_penalty ｜ affects_this_result | 0/5 w0 c0 u5 | 2/5 w3 c0 u0 | 0/5 w3 c0 u2 | 3/5 w1 c1 u0 |
| other_time_penalty ｜ does_not_affect | 0/7 w0 c0 u7 | 4/7 w3 c0 u0 | 1/7 w0 c0 u6 | 3/7 w4 c0 u0 |
| own_relegation ｜ affects_this_result | 0/4 w0 c0 u4 | 4/4 w0 c0 u0 | 1/4 w0 c0 u3 | 4/4 w0 c0 u0 |
| own_relegation ｜ does_not_affect | 0/4 w0 c0 u4 | 0/4 w4 c0 u0 | 0/4 w1 c0 u3 | 0/4 w4 c0 u0 |
| own_time_penalty ｜ affects_this_result | 0/4 w0 c0 u4 | 4/4 w0 c0 u0 | 0/4 w1 c0 u3 | 4/4 w0 c0 u0 |
| own_time_penalty ｜ does_not_affect | 0/4 w0 c0 u4 | 1/4 w3 c0 u0 | 0/4 w1 c0 u3 | 0/4 w4 c0 u0 |

### 容忍規則（補充 01）

| 裁決類型｜gold | 9B（LM Studio） | 27B（LM Studio） | gemma-4-26b-a4b（gputw） | Claude Haiku 5.5 |
|---|---|---|---|---|
| other_disqualification ｜ affects_this_result | 4/15 w6 c5 u0 | 8/15 w7 c0 u0 | 0/15 w5 c0 u10 | 6/15 w9 c0 u0 |
| other_disqualification ｜ does_not_affect | 11/17 w4 c2 u0 | 14/17 w3 c0 u0 | 3/17 w0 c0 u14 | 14/17 w0 c2 u1 |
| other_relegation ｜ affects_this_result | 0/4 w3 c1 u0 | 2/4 w2 c0 u0 | 0/4 w2 c0 u2 | 2/4 w2 c0 u0 |
| other_relegation ｜ does_not_affect | 3/8 w2 c3 u0 | 5/8 w3 c0 u0 | 3/8 w0 c0 u5 | 6/8 w0 c1 u1 |
| other_time_penalty ｜ affects_this_result | 1/5 w4 c0 u0 | 2/5 w3 c0 u0 | 0/5 w3 c0 u2 | 3/5 w1 c1 u0 |
| other_time_penalty ｜ does_not_affect | 4/7 w2 c1 u0 | 4/7 w3 c0 u0 | 1/7 w0 c0 u6 | 3/7 w4 c0 u0 |
| own_relegation ｜ affects_this_result | 1/4 w3 c0 u0 | 4/4 w0 c0 u0 | 1/4 w0 c0 u3 | 4/4 w0 c0 u0 |
| own_relegation ｜ does_not_affect | 0/4 w4 c0 u0 | 0/4 w4 c0 u0 | 0/4 w1 c0 u3 | 0/4 w4 c0 u0 |
| own_time_penalty ｜ affects_this_result | 4/4 w0 c0 u0 | 4/4 w0 c0 u0 | 0/4 w1 c0 u3 | 4/4 w0 c0 u0 |
| own_time_penalty ｜ does_not_affect | 0/4 w4 c0 u0 | 1/4 w3 c0 u0 | 0/4 w1 c0 u3 | 0/4 w4 c0 u0 |

## 機械觀察（不作詮釋）

- 「本人被降級或罰時、但名次不變」（gold＝does_not_affect，8 份）：Haiku 0/8、27B 1/8、9B（容忍）0/8，幾乎一律判影響。
- 「別人被取消資格」且 gold＝affects（15 份，被取消資格的人排在目標前面）：27B 8/15、Haiku 6/15、9B（容忍）4/15。
## 題目設計的疑點（事後描述，不作結論、判定不變）

- 「本人被降級或罰時、但名次不變」那 8 份（gold＝does_not_affect），在三個格式可讀的模型上幾乎全被判成影響：9B（容忍）0/8、27B 1/8、Haiku 0/8。
- 提示問的是這份裁決「影不影響這一筆結果」。這種裁決確實改了該選手的時間或紀錄，只是名次沒變；把它標成「不影響」，可能與一般語意不合。
- 門檻批提示對「影響」的定義原文（`gate_ability/prompt.txt`）：

  > For each ledger-entry check below, judge whether that ruling changes this result.
  > The value is the rider's status and place on this stage. Judge every ruling on its own: a ruling
  > changes this result if, by itself, it moves this rider's place or status (compare the places and
  > times in the draft source); a ruling that leaves the place and status as they are does not.

- 把這 8 份拿掉後（72→64 份；affects 32、does_not_affect 32）的正確率。只是描述，資格判定不變：

| 模型 | 規則 | 合計（64 份） | affects（32） | does_not_affect（32） |
|---|---|---|---|---|
| 9B（LM Studio） | 原規則 | 0/64＝0.000 | 0/32＝0.000 | 0/32＝0.000 |
| 9B（LM Studio） | 容忍（補充 01） | 28/64＝0.438 | 10/32＝0.312 | 18/32＝0.562 |
| 27B（LM Studio） | 原規則 | 43/64＝0.672 | 20/32＝0.625 | 23/32＝0.719 |
| 27B（LM Studio） | 容忍（補充 01） | 43/64＝0.672 | 20/32＝0.625 | 23/32＝0.719 |
| gemma-4-26b-a4b（gputw） | 原規則 | 8/64＝0.125 | 1/32＝0.031 | 7/32＝0.219 |
| gemma-4-26b-a4b（gputw） | 容忍（補充 01） | 8/64＝0.125 | 1/32＝0.031 | 7/32＝0.219 |
| Claude Haiku 5.5 | 原規則 | 42/64＝0.656 | 19/32＝0.594 | 23/32＝0.719 |
| Claude Haiku 5.5 | 容忍（補充 01） | 42/64＝0.656 | 19/32＝0.594 | 23/32＝0.719 |

固定答法基準（64 份）：「一律判不影響」32/64＝0.500；「一律判影響」32/64＝0.500。

- 紀錄：本機 `~/dev/ops/redo_runs/pilot_w_20261202/gate_api_{gputw,haiku}/`、`addendum02/`（附 SHA256SUMS），不進 git。

## 更正與補充（2026-12-03，獨立查證之後；以上原文不改）

- 嚴格解析（U2）的結果：9B、27B 與主分析相同；Haiku 41/72（無法解析 4）；gemma-4-26b 2/72（無法解析 68）。四個模型都不符資格。
- 「題目設計的疑點」裡「可能與一般語意不合」一句是詮釋，應讀在提示定義的引文之後。拿掉那 8 份後，27B 0.672、Haiku 0.656，仍低於 0.70。
- 門檻批設計的缺點：那 8 份（本人被罰但名次不變）在門檻批判成「影響」算錯，但主批照 U1（S0 重算），同樣的誤判不扣分。判定不因此改變。
- gemma-4-26b 若把直接寫成字串的判斷算進去，是 39/72（affects 8/32），仍不合格。所以它落榜不只是格式問題。
- 27B 開著模型內建的 MTP 推測解碼，9B 沒有；見凍結後註記 03。
- 原文說的 SHA256SUMS 指 `addendum02/`。四個門檻批目錄的 SHA256SUMS 與提交的清單是 2026-12-03 才補上的（`GATE_RUNS_SHA256SUMS.txt`）。
- 細節：`CORRECTION_01_20261203_VERIFICATION.md`。
