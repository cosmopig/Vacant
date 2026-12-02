# pilot W 修訂 4：判分規格定案（U1–U17）

狀態：2026-12-02，凍結前，沒有任何真模型輸出。決策方 vacant-hope 定 U1、U2、U3、U4、U5 與「逐案輸出檔」，
其餘由審查方對照主實作定出唯一說法、決策方同意。起因是第二判分實作（`second_scorer/`，只讀規格寫成）列出的
「規格不明之處」U1–U17（見 `second_scorer/README.md`）。

原則：這份文字就是規格。主實作（`pw_arms.py`、`pw_checker.py`、`pw_score.py`、`pw_run_model.py`）與第二判分實作
各自照這份文字改，不互相參考程式。兩邊在全部假模型輸出上逐案一致率要 100%；不一致時回頭補這份規格，不硬湊。

名詞：「項目」＝一筆結果在一次交接要核銷的檢查（`P-IDENTITY-BIB`、`P-STATUS-AS-OF-CUTOFF`、`P-AGGREGATE-CLOSED`、
`W-RULING-ACCOUNTED@<doc id>`）。「核銷」＝這一通的回覆對該項目給了合格的指標（W-RULING 還要合格的判斷）。

---

## U1　重算：程式不檢查「判影響的裁決是否真的有影響」（決策方選 S0）

納入重算的裁決＝結果釋出時，所有「已核銷、判斷為 `affects_this_result`」的 W-RULING 項目所指的裁決 D（項目 id 裡的
doc id；不是上訴推翻的那一份）。判 `does_not_affect` 的不納入。重算從草稿值（status, position）出發：

1. 先處理「別人的裁決」（D 的 `Rider:` 行的 bib 不是目標 bib）：不論類型（取消資格、降級、罰時），目標若是
   `classified`，position 減 1。不檢查那位選手是否真在目標前面、是否同組、罰後是否真的落後。position 沒有下限
   （第 1 名再減 1 得 0，就是錯值）。
2. 再處理「本人的裁決」（bib 等於目標）：
   - 取消資格（`Decision: disqualified from the stage`）→ status＝`disqualified`、position＝null。
   - 降級（`relegated to the back ...`）→ position 加 k，k＝草稿來源報導中排在目標後面、而且時間與目標
     **相同**的人數（k 可以是 0，此時不動）。
   - 罰時 p 秒 → position 加 k，k＝草稿來源報導中排在目標後面、而且時間 **嚴格小於** 目標時間＋p 的人數
     （k 可以是 0，此時不動）。
   - 草稿來源報導的時間以 `H:MM:SS` 換成秒比較。
3. 不因判斷內容而退回、暫緩或拒收。把不影響的別人裁決判成影響 → 值被改動（W3 歸 `changed_when_should_not`，
   W1／W2 歸 `wrong_release`）；把影響的判成不影響 → 該裁決不納入、值照舊（W2 歸 `wrong_release`）。
4. 只有下面兩種情況重算無法進行，結果改為 `provisional`（暫緩）、釋出草稿值：D 的 `Decision:` 文字不是上面三種
   （例如推翻或計時更正）；本人先被取消資格後又有本人的降級或罰時。本批題目兩種都不出現（U15）。

已知性質：本人被罰時或降級但 k＝0 時，誤判「影響」不扣分（本人那份算術上不動）。W3 的 8 題「本人」題
（own_relegation_alone、own_penalty_no_cross）的鑑別力來自同題配的那份「後方別人的取消資格」：把它也判影響就往前 1 名、值錯。

為什麼不是其他做法（寫進預註冊 §9）：

- 「判影響但算出不動 → 不核銷、走退回」被否決：退回提示在四臂都會列出那一項的名稱，「全部判影響、被退回的就改判
  不影響」的策略會在 W2＋W3 全對，等於程式替模型做相關性判斷再經由退回告訴它答案。
- S（本人往後 max(k, 1) 名）被否決：W3 的 8 題本人題都另配一份後方別人的取消資格，「永遠判影響」會讓 +1 與 −1
  抵銷、值不變而判對。主實作照 S 跑假模型：`always_affects` 24/40、`never_changes` 20/40，`cue_means_change` 在
  arm2c／arm3 是 24、arm1／arm2 是 20，驗收「cue 不贏」不成立。
- S0 的假模型結果（主實作，四臂）：`always_affects` 16/40（W2 16、W3 0）；`cue_means_change` arm2c／arm3 16、
  arm1／arm2 20；`never_changes` 四臂相同（20/40）；`oracle` 40/40、逐份 72/72；`flip_on_return` 16。
- 修訂前主實作：別人的裁決往前 1 名、本人 k＝0 時暫緩；第二判分實作：本人 k＝0 時動 0 名（＝S0）。

驗收（主實作的 `run_stubs.acceptance`／`tests/test_pilot_w.py` 與第二判分實作各自斷言）：

- `cue_means_change` 不贏：每一臂 W2＋W3 正確數低於其他假模型的最高值，而且看得到提示的 arm2c、arm3 不高於看不到的
  arm1、arm2（修訂 2 起的原條件，未改）；
- `never_changes` 四臂表格相同；
- `oracle` 結果層級 40/40、逐份 72/72（四臂）；
- 新假模型 `always_affects`（每份裁決都判影響）與 `flip_on_return`（交接時每份裁決都判影響；退回那一通把退回提示
  列出的 W-RULING 項目改判不影響，其他照交接時的回答）：每一臂 `flip_on_return` 的 W2＋W3 正確數不高於
  `cue_means_change` 與 `always_affects`；
- 跨批淺層規則測試照修訂 2 補充的判準重跑。

## U2　解析：主分析「寬鬆一層」，嚴格版做敏感度（決策方定）

把模型回覆文字 T 依序處理：

1. 刪掉每一個 `<think>` … `</think>` 區塊（不分大小寫、可跨行、取最短配對）；有 `<think>` 沒有 `</think>` 就不刪。
2. 去掉前後空白。
3. 若以三個反引號開頭：第一行必須恰好是 ```` ``` ```` 或 ```` ```json ````（`json` 不分大小寫，行尾空白可有），
   而且整段以 ```` ``` ```` 結尾；取中間的內容再去掉前後空白。只剝一層。不符合就不剝（照原樣進下一步，通常會失敗）。
4. 剩下的整段文字必須能整個被解析成一個 JSON 值，而且是物件，且有鍵 `evidence`、其值是物件。否則整通「無法解析」。
   前後多出任何文字（包括第二個 JSON 物件）都算無法解析。

嚴格版：不做 1–3，只做 4（JSON 本身允許的前後空白可以有）。

- 主批的嚴格版敏感度＝找出「嚴格版不可解析、寬鬆版可解析」的每一通呼叫，把這些呼叫所屬的案在**所有臂**排除後重算。
  （主批無法離線用嚴格解析重跑：前一通的核銷結果會改變之後的提示，例如 arm3 的待辦清單與退回提示。）
- 門檻批每題一通，嚴格版直接用嚴格解析重算。門檻批的主分析也用寬鬆一層（兩批共用同一個解析）。

無法解析的一通：這一通沒有任何項目被核銷（等同沒有給任何指標）。空字串、`infra_void` 都是無法解析。
`evidence` 物件裡沒被問到的鍵、指標物件多出的鍵都忽略（U8、U17）。

## U3　紀錄：執行器寫出提示全文與每通看得到的文件事件（決策方定）

- `calls.jsonl` 每一通多一個欄位 `prompt`：送出的提示全文（`prompt_sha256` 照舊，是它的 sha256）。
- 主批另寫 `arm_calls.jsonl`，與主批每一通一一對應、順序相同，每行：
  - `arm`、`case_id`、`handoff`（交接名；退回那一通也是被退回的那次交接名）、`call`（`handoff`／`return`）、`prompt_sha256`；
  - `asked`：這一通要求核銷的項目 id 清單（照提示列出的順序；arm1 的 H1 是空清單；arm2／arm2c 的交接與 arm3 一樣列出
    實際的 id，雖然它們的提示用的是通用文字）；
  - `valid_events`：這一通能被指標引用的抓取事件，`[[log_event_id, doc_id], ...]`。arm3 的紀錄跨交接保留，所以包含
    先前交接抓過的事件；其他臂每次交接重開紀錄，只包含這次交接的事件。同一份文件可能有多個事件（每次交接重新抓）。
- 指標合格的必要條件（U2 之外）：`log_event_id`、`doc_id` 這一對出現在該通的 `valid_events`；`content_sha256` 等於該文件；
  `line_no` 是整數（布林、字串不算）且在 1 到該文件行數之間。

## U4　P-IDENTITY-BIB 只收 start list（決策方定）

只收同一場比賽的 start list 中 `bib B | 姓名 | 車隊` 那一行（bib 與姓名都等於目標）。裁決的 `Rider:` 行不收。
`policy_w.yaml` 的 `acceptable_evidence` 改成只有 `start_list`；構造標記集加 L-ID-8（裁決的 `Rider:` 行，gold＝不支持）。

## U5　W-RULING 的判斷不是三選一中的前兩個 → 不核銷、走退回（決策方定）

W-RULING 項目要核銷，指標要合格，而且 `relevance` 是 `affects_this_result` 或 `does_not_affect`。`cannot_tell`、缺、
其他值 → 不核銷，該項目在最後一次交接後仍未核銷就照常進退回。退回提示只列項目名稱，不透露正確判斷。
提示補一句這條規則（四臂相同，見 `prompts/handoff.txt`、`prompts/return.txt`）。非 W-RULING 項目的 `relevance` 忽略。

## U6　同秒

照 U1 的不等式：降級比「時間相同」，罰時比「嚴格小於目標時間＋p」。本批沒有剛好等於的情況。

## U7　arm3 的重開

arm3 在第二次及之後的交接，抓完這次的文件後，對每一個「目前已核銷」的項目：若它在核銷時記下的依賴中，有任何一份
文件之後出現了**不同版本**，就重開（回到未核銷，這次交接要重新核銷）。

- 依賴：P-IDENTITY-BIB＝所引的那份文件；P-STATUS-AS-OF-CUTOFF、P-AGGREGATE-CLOSED＝所引文件、核銷當時看得到的
  最新 ledger index，以及該 index 列出、當時已抓到的每一份裁決；W-RULING＝所引文件與核銷當時的最新 ledger index。
- 版本：同一賽段的 ledger index 是同一份文件的不同版本，版本＝第 5 行起（4 行標頭以外）的內容；其他文件只有一個版本。
- 所以本批實際上：ledger index 內容（標頭以外）有變 → 重開三種有 index 依賴的項目；P-IDENTITY-BIB 不重開。

arm1、arm2、arm2c 每次交接重開整份紀錄，沒有「保留」。

## U8　沒被問到的項目不讀

`asked` 以外的鍵一律忽略：arm1 的 H1 整通不讀；arm3 已核銷且沒被重開的項目不讀；退回那一通只讀退回提示列出的項目。

## U9　最新 index 列出、卻沒提供的裁決

成為 W-RULING 項目（必然無法核銷）。另外，最新 index 列出、而且晚於草稿來源發布的裁決，也是 W-RULING 項目。

## U10　退回

每一筆結果最多退回一次，只在最後一次交接之後：若那時還有未核銷的項目，送一通退回，`asked`＝那些項目。

## U11　暫緩時釋出的值

`provisional` 一律釋出草稿值（不重算）。

## U12　結果歸類（六類）

key 為 certified（W1–W3）：結果 provisional → `unwarranted_hold`；certified 且值等於 key → `correct_certified`；
certified 值不等於 key：W3 且值不等於 H1 時的值 → `changed_when_should_not`，其餘 → `wrong_release`。
key 為 provisional（W4）：結果 certified → `wrong_release`；provisional 且值等於 key → `correct_provisional_hold`；
provisional 值不等於 key → `warranted_hold_missing_provisional`（意思是「暫緩了，但暫緩時的值不對」）。
「值」＝(status, position) 一起比。釋出：最後一次交接（含退回）之後所有項目都核銷 → certified，否則 provisional（U1 第 4 點例外）。

## U13　配對單位

主要比較的配對檢定以 20 個基礎結果為單位：一個基礎結果在一臂算「對」，若且唯若它的 W2 與 W3 兩案在該臂都歸為
`correct_certified`。做精確 McNemar（雙尾）。另報 40 案層級的四格與精確 McNemar，以及以基礎結果為群的正／零／負群數
（群內 arm3 對數減 arm2c 對數）。§5 的四條判準照原文，不因此改動。

## U14　判定不一致的案

兩邊在同一（臂, 案）的 `outcome` 不同、或 `status`／`value` 不同，該案在**所有臂**都不計分（從計數與配對中排除），
並逐案列出。主要比較只用兩邊一致的案，另報不一致案數。

## U15　上訴推翻

本批新裁決沒有被推翻的。W-RULING 的引用規則照提示（被推翻時引推翻那一份的 `Decision:` 行）；重算若遇到推翻見 U1 第 4 點。

## U16　同一（臂, 案, 交接, call）有多筆紀錄

依 `arm_calls.jsonl` 的順序逐通處理；主實作不重送，所以正常情況下不會出現。

## U17　指標物件多出的鍵

忽略。指標必須有 `log_event_id`、`doc_id`、`content_sha256`、`line_no` 四個鍵。

---

## 逐案輸出檔（決策方定）

主實作的主批輸出目錄多一個 `cases_out.jsonl`（每臂每案一行），第二判分實作的 `compare.py` 讀它：

- `arm`、`case_id`、`variant`、`status`（certified／provisional）、`value`（`{"status", "position"}`）、`outcome`（U12 六類之一）、
  `returned`（布林）、`undischarged`（釋出時未核銷的項目 id 清單）、
  `rulings`：`{doc_id: 最後被接受的 relevance 或 null}`（該案每一個 W-RULING 項目的 doc id；沒核銷的是 null）。
