# 紀錄解碼器＋監控台：現況盤點與設計提案（2026-11-30）

> 範圍：只讀程式碼與 repo 內樣本，不改任何既有檔、不寫產品碼。基準分支 `auto/redo`（`cd82c9f7b`）。
> 行號以該 commit 為準。題目寫的 `src/` 在本 repo 對應 `vacant_network/`（repo 沒有 `src/` 目錄）。
> 量測腳本：`tools/research/measure_record_size.py`；量測輸出：`tools/research/record_size_20261130.json`。
> 措辭：紀錄是「可究責／可查核／竄改可察覺」，不是完整的；查不到的寫查不到。

---

## A. 盤點

### A1. Vacant 現在寫出哪些紀錄檔

`docs/AUDIT_RECORD_V1.md` §1（L29–38）已列出五種「可究責」來源；下表補上同一層的旁檔與未簽章日誌。路徑以 `$VACANT_HOME`（預設 `~/.vacant`）為根。

| # | 檔案 | 格式 | 每筆欄位 | 誰寫、何時 | 簽章／鏈接 | 回收／壓縮 |
|---|---|---|---|---|---|---|
| 1 | `trace/projects/<key>/chain.ndjson`（＋封印卷 `chain-NNNNNN.ndjson[.gz]`） | JSONL（canonical JSON 一行一筆） | `stream_id, branch_id, seq, prev_hash, ts_ms, type, payload, sig`（`logbook.py` L1–9、L41–51、L66–75） | `trace/recorder.py::Recorder._append`（L421–532）；被 `pre/post/denied/prompt/close/append` 呼叫；觸發點是 agent 掛鉤（`trace/capture.py::observe` L509–580） | Ed25519；`prev_hash`＝前一筆 canonical 的 sha256（`logbook.py` L54–58）；`stream_id`＝創世筆雜湊；金鑰 `intake/keys/verifier/identity.key`（`intake/keys.py`；可用 `VACANT_SIGNING_KEY_PATH`／`VACANT_KEYS_DIR` 改，見 `docs/RECORD_HARDENING_20261126.md` §3）；簽章者清單 `intake/trust.json`；外部錨 `head.json`（L530–531）、任務帳本 `trace_head`、`vacant trace anchor`（`trace/anchor.py`） | 活動卷超過 2 MiB 或 2000 筆就封印（`recorder.py` L58–59、L443–505），封印卷 best-effort gzip（L498–503、`compact_sealed_volume` L250–284）；簽章鏈本身永不刪（`docs/RETENTION.md` L34–35） |
| 2 | `trace/objects/<2碼>/<sha256>` | 原始位元組（內容定址 blob） | 無結構；檔名＝內容 sha256 | `trace/workspace.py::Blobs.put_bytes`（L112–142）；工具輸入、輸出（截 2 MiB，`recorder.py` L60、L910）、提示原文、逐字稿、工作區索引、檔案版本 | 不簽；鏈上存 sha256，讀時重算（`Blobs.get` L149–153） | `retention.py::compact_trace`（L1217）、`auto_gc`（L2873）；預設不刪被鏈引用的物件（`collect_project_blob_refs` L890）；`--allow-breaking-chain-references` 才刪，刪前簽 `objects_evicted`（L1209） |
| 3 | `trace/projects/<key>/state.json` | JSON（整檔原子換） | `workspace, last_index, pending{step→暫存}, sessions, subagents, children, deferrals, n_steps, index_key…` | `Recorder._save`（L342–344），每次 `pre/post/settle/close` | **不簽**（工作狀態，不是紀錄） | 不回收 |
| 4 | `trace/projects/<key>/head.json` | JSON | `{seq, hash}` | `_append` 每筆後（L530–531） | 不簽；供截短偵測 | — |
| 5 | `trace/projects/<key>/perf.jsonl` | JSONL | `ts, agent, event, ms` | `capture.py::_perf`（L611–621），每個掛鉤 | 不簽 | 未見回收碼（查不到） |
| 6 | `trace/projects/<key>/delivery.json`／`delivery.md`／`feedback_state.json` | JSON／Markdown | 交件說明、回饋狀態 | `trace/finalize.py`、`stopcheck.py`、`zerostop.py`（讀端見 `statusboard.py` L258、L380；`audit_export.py` L785） | 不簽 | — |
| 7 | `intake/ledger/<task_id>.ndjson` | JSONL（同 logbook 格式） | 同 #1；`payload` 帶 `schema=vacant-ledger/1, task_id` | `intake/ledger.py::Ledger.append`（L110–124）；`vacant do`（`adapters/run.py` L404–466、L539）、`intake/flow.py`、`recipients.py` | 同 #1 的 verifier 金鑰；**每次追加整檔重寫**（`Logbook.save` → `atomic_write_bytes`，`logbook.py` L206–209） | 不刪；`DEFAULT_KEEP_DECISIONS` 只管被裁決引用的隔離區物件（`docs/RETENTION.md` L28） |
| 8 | `intake/hooks/events.jsonl`、`errors.jsonl`、`*.log` | JSONL／文字 | `ts, agent, event, kind, tool, action, contract, command_sha256, …` | `adapters/hook.py::_log`（L166–176、L494–506） | 不簽 | 超過 2 MiB 截斷（L171–174、`retention.compact_logs` L2333） |
| 9 | `<vrun_root>/<run_id>/receipts_<ARM>.ndjson`＋`.pub.json`、`rows.jsonl` | JSONL（logbook 格式） | `ws_attempt`／`ws_verdict` 等（`vrun/receipts.py` L1–40） | `vrun/launcher.py`、`receipts.py`、`gateshim.py` | 每跑一次性金鑰（不落盤），`vrun/verify_receipts.py` 驗 | 不回收 |
| 10 | `possess/proxyd/wire/index.jsonl`＋`<call>.req.bin/.resp.bin` | JSONL＋二進位 | 每通模型呼叫一列（sha256、狀態、耗時，`vrun/wireproxy.py` L35、L390–396、L473、L556） | `vrun/wireproxy.py` | 不簽 | — |
| 11 | 舊生態（`vacant up`）的 `Envelope`／`ReviewEnvelope` | 記憶體＋logbook | `v, from, to, seq, prev_hash, ts_ms, kind, body, sig`（`envelope.py` L1–7） | `gateway.py` 等 | Ed25519 | 不屬安裝後產品路徑（`CLAUDE.md` 程式碼地圖），本設計不處理 |
| 12 | `ops/redo/redo.py` 的輸出 | JSON 報告（`vacant.redo.report/1`，L1800） | — | 實驗 harness，不是產品 | 未簽（查到的只有報告 schema）；`ops/redo/audit/**/feedback_chain_hashed.ndjson` 是**只留雜湊**的匯出（`ops/d2/export_expT_audit.py` L76） | — |

**驗證指令（現有）**：`vacant trace verify [--objects] [--verify-hashes] [--json]`（`trace/cli.py` L312–374；鏈＋`head.json`＋帳本錨，`stopcheck.verify_anchored`）、`vacant trace anchor [--check FILE]`（L626）、`vacant gc --verify`／`--verify-objects`、`vacant task report`（帳本逐條驗）、`vacant audit list|show|export`（`audit_export.py`，`cli.py` L708–713、L973）。驗鏈演算法：`Logbook.verify_chain`（`logbook.py` L168–195）＋多卷封印檢查（`recorder.py::verify` L1242–1324：卷號連續、`volume_seal` 的 `sha256_prefix`／`entry_count`／`last_entry_hash`）。

**單筆上限與溢出**：payload 上限 64 KiB（`logbook.py` L34、L148）。超過 64 項的 `writes/reads/changes` 移進 blob、事件只留前 64 筆＋`*_blob`＋`n_*`（`recorder.py` L78、L100–114）；整筆仍太大就只留 `step,n,actor,tool,observed_at`＋`payload_blob`（L110–113）。

### A2. 事件型別與它們能回答的問題

病歷鏈型別全集：`recorder.py` L51–55（`EVENT_TYPES`，24 種）。寫入位置與可回答的問題：

| 型別 | 寫入位置 | 能回答 | 欄位 |
|---|---|---|---|
| `trace_genesis` | `recorder.py` L509 | 哪個工作區、誰簽 | `workspace, signer` |
| `session_seen` | L798、L817 | 有哪些 agent／工作階段出現過、模型（自稱） | `actor{platform,session,agent,agent_type,model}` |
| `step` | L930（post）、L947（denied）、L997（沒等到 post） | **做了什麼**（`tool`＋`input_blob`）、**改了什麼檔**（`writes[{path,kind,before,after}]`）、**讀了什麼**（`reads`，宣告式）、**結果**（`output_blob`、`error`、`error_preview`、`denied`）、**花多久**（`wall_ms`）、平行（`concurrent_with`）、缺口旗標（`pre_missing/post_missing/writes_unknown`）、子 agent 代寫（`delegated`） | L912–929 |
| `unrecorded_change` | L682、L847、L1015、L1158 | 沒有任何一步解釋得了的改動（缺口，不歸給任何人） | `changes, before_index, after_index, observed_at, next_actor` |
| `prompt` | L1051 | 人／`vacant do`／子 agent 結果／隊友訊息／Vacant 回饋說了什麼（原文在 blob） | `session, source, text_blob, tool_use_id, agent, spawned_by`（`source` 種類見 L1030–1035） |
| `transcript` | `capture.py` L680 | 工作階段／子 agent 逐字稿的雜湊、大小、自稱模型 | `actor, role, path, size, sha256, models_claimed` |
| `model_usage` | `capture.py` L1167 | **花多少 token**、幾次呼叫（agent 自報，`observed_by=agent_claim`） | `docs/RECORD_HARDENING_20261126.md` §1 |
| `session_closed` | L1163 | 工作階段何時結束、還開著哪些步 | `actor, reason, final_index, open_steps` |
| `review` | `zerostop.py` L318、L334 | 「說做完」時查了什麼、退回幾輪、哪些沒過 | `action, round, findings, resolved, left_open…`（讀端 `statusboard.py` L352–358） |
| `nudge`／`ended` | `budget.py` L115；`zerostop.py` L768、L811 | 回合預算提醒、結束時的檢查 | `session, turn, budget, checked, missing, findings` |
| `finding`／`flag` | `stopcheck.py` L131–136；`trace/cli.py::cmd_flag` L441–493 | 驗收或人指出的錯處、狀態 | `finding_id/flag_id, status, location, note` |
| `consequence` | `stopcheck.py` L145；`actors.py` L328 | 這一跑的結果（信譽重播用） | `outcome, adoption…` |
| `coverage` | `recorder.py` L501、L513、L690、L697、L778、L782；`capture.py` L669 | 觀察本身的狀態（掃描停用、背景基線、斷尾修復、逐字稿讀不到） | — |
| `source_check/snapshot/guard/fetch` | `trace/sources.py` L426、L568、L633–635、L690、L1018 | 繳付物裡的值從哪個網頁／檔來、重讀是否一致 | — |
| `checkpoint_restore` | `trace/evidence.py` L2658 | 回到某個存檔點 | `target_index` |
| `restart_receipt` | `adapters/restart.py` L6909 | restart 模式每次嘗試、驗收、交付哪一次 | `docs/AUDIT_RECORD_V1.md` §6.1 |
| `volume_seal`／`volume_reclaimed`／`objects_evicted` | `recorder.py` L486；`retention.py` L612、L1209 | 鏈的維護動作（封卷、回收卷、明示刪 blob） | — |

任務帳本型別：`intake/ledger.py` L53–70（`task_opened, contract_locked, attempt_started, attempt_ended, candidate_frozen, decision, review_recorded, approval_recorded, released, release_refused, withdrawn, infra_void, hook_event, trace_head, trace_broken, trace_error`）——回答「這個任務開了幾次嘗試、每次 rc／牆鐘、裁決、放行與讀回」。

**現在沒有記、人會想知道的**：

| 缺的資訊 | 現況 | 依據 |
|---|---|---|
| 模型的推理／回覆文字 | 不在鏈上；只在逐字稿 blob（Claude／Codex 工作階段結束時封存，`transcript`），pi／OpenCode 沒有逐字稿封存路徑（查不到） | `capture.py` L655–681 |
| 「現在正在跑的那一步」 | `pre` **不寫鏈**，只寫 `state.json.pending`；鏈上要等 `post` 才出現 | `recorder.py` L831–871 |
| 子 agent 的派工與回報 | 派工＝父 agent 的一般 `step`（`tool_kind=agent`）＋子 agent 收到的 `prompt(source=parent_agent)`；回報＝`prompt(source=subagent_result)`（Claude `<task-notification>`）；`SubagentStart/Stop` **只寫 `state.json.subagents`**，不上鏈；pi 子行程的父子對應 `link_child` 也只寫 `state.json.children` | `recorder.py` L1053–1123；`capture.py` L244–265 |
| agent 之間的訊息 | 只有 Claude 送進來的 `<teammate-message>`／`<cross-session-message>` 被分類成 `prompt(source=other_actor)`；寄件方 id 只用來分類，未見寫入 payload（查不到） | `capture.py` L173–188、L248–262 |
| 權限詢問與人的回答 | 沒有對應事件；OpenCode `permission.ask` 宣告了但不觸發；Claude `PermissionRequest`／`Notification` 掛鉤沒安裝 | `agents.py` L108–114、L528–531 |
| Vacant 自己的拒絕之外的掛鉤決策 | `events.jsonl` 有（未簽），鏈上只有 `denied` 步與 `review` | `hook.py` L494–506 |
| 每步的 token／費用 | 只有回合／工作階段層級的 `model_usage`（自報） | `capture.py` L1097–1167 |

### A3. 各轉接層拿得到什麼

| 轉接層 | 安裝的事件 | 子 agent／多 agent 資訊 |
|---|---|---|
| Claude Code | `PreToolUse, PostToolUse, PostToolUseFailure, SubagentStart, SubagentStop, UserPromptSubmit, Stop`（`agents.py` L108–114）；`SessionEnd` 由 `ACTIONS` 認得（`capture.py` L50–57） | 掛鉤 payload 有 `agent_id/agent_type`（`capture.py` L452–455）→ 子 agent 的每一步歸得到；`SubagentStop` 帶 `agent_transcript_path` → 封存子 agent 逐字稿（`capture.py` L558–566）；`<task-notification>`＝回報；隊友訊息＝`other_actor` |
| Codex | `CODEX_EVENTS`＝`UserPromptSubmit, PreToolUse, PostToolUse, SubagentStart, SubagentStop, Stop, SessionEnd`（`agents.py` L1016–1017） | 同 Claude 的 `agent_id/agent_type`；rollout 逐字稿有 `function_call.call_id` 對自稱模型（`capture.py` L640–652）；apply_patch 失敗與長跑行程不發 PostToolUse → `post_missing`（`recorder.py` L19–22） |
| OpenCode | 外掛 `tool.execute.before/after`、`event`（`session.created`、`session.idle`…）（`agents.py` L743–781） | 子 session（`parentID`）＝子 agent（`capture.py` L456–461）；沒有 SubagentStart/Stop；`permission.ask` 不觸發；`opencode run` 第一次 idle 就結束（`CLAUDE.md` 口徑段） |
| pi | 擴充 `before_agent_start, input, tool_call, tool_result, turn_end, agent_before_settle, session_shutdown`（`agents.py` L388–464） | 子 agent＝另一個 pi 行程，靠 `VACANT_PI_PARENT` 標記＋`link_child` 用任務文字對父呼叫（對不到不猜）（`capture.py` L462–467、L526–531；`recorder.py` L1092–1123） |
| `vacant do` | 不是掛鉤，是外層：每次嘗試寫帳本 `attempt_started/ended`、`infra_void`（`adapters/run.py` L404–466）；內層 agent 的掛鉤照樣寫病歷，`VACANT_DO_RUN` 把工作階段標成 `do:<run>`（`capture.py` L522–525） | 只看到行程層級；子 agent 細節靠內層掛鉤 |

結論：**子 agent 的「誰做了哪一步」在 Claude／Codex／OpenCode 的掛鉤層拿得到並上鏈**（`actor.agent`）；「子 agent 何時開始／結束、由哪一步叫出」目前只在未簽的 `state.json`；**agent 之間訊息的內容與寄收件人**只有 Claude 的一部分以 `prompt` 進鏈，其他三家查不到對應掛鉤。

### A4. 即時性與並行讀

- **病歷鏈是邊做邊寫**：每個 `post`／`denied`／`prompt` 當下 `open("ab")`＋整行寫入＋`fsync`，持專案 `flock`（`recorder.py` L346–353、L518–527）。可以 tail。
- 寫入不是單一 syscall 的原子操作：同一次可能連寫 2–3 行（創世＋修復＋事件，L506–516）。讀端要**只吃以 `\n` 結尾的行**，半行留到下一輪——`_book()` 已經這樣做（L370–375）。寫到一半被砍的半行會在下一次追加前被搬到 `chain.torn.<ms>`（L404–419）。
- **封卷會換檔**：`os.replace(chain.ndjson → chain-NNNNNN.ndjson)` 再 gzip（L491–503）。tail 端要偵測 inode 改變、把舊 inode 讀完再開新檔。
- `head.json`、`state.json` 用 `atomic_write_*`（tmp＋fsync＋replace，`atomic.py` L25–37），讀到的一定是完整舊版或新版；讀鏈與讀 head 之間可能插進一筆，`_consistent_snapshot` 重讀兩次處理（`recorder.py` L1221–1233）。
- **任務帳本每次追加整檔重寫**（`ledger.py` L119–123 → `logbook.py` L206–209）：讀端永遠看到完整檔，但 `tail -f` 不適用（inode 每次換）、追加成本 O(n)。
- `events.jsonl`／`perf.jsonl` 無鎖 `open("a")` 單行寫入；未簽、會被截斷（`hook.py` L166–176）。
- 「正在跑的工具」只在 `state.json.pending`（L849）；監控台若要即時顯示，必須讀這個未簽檔，畫面要標「未簽、即時狀態」。
- 現有 `vacant dashboard` 是 3 秒輪詢（`statusboard.py` L710），有每專案事件快取（L160–183）。

### A5. 體積（實測，`tools/research/record_size_20261130.json`）

腳本掃 `tests/data, ops/eval, ops/accountability, ops/intake, ops/redo, runs, examples, docs`，依首行內容判斷種類；位元組＝UTF-8 行長＋換行。執行 0.7 秒左右。

| 種類 | 檔數 | 筆數 | 總位元組 | 每檔中位數 | 固定欄位占比（不含 payload） |
|---|---|---|---|---|---|
| 病歷鏈 `trace` | 39 | 388 | 293,379 | 5,452 | 145,262 / 293,379 |
| 收據 `receipts`（vrun／實驗） | 1,143 | 22,529 | 17,435,094 | 4,187 | 8,602,117 / 17,435,094 |
| 雜湊匯出 `hashed` | 758 | 1,350 | 742,796 | 552 | — |
| 通道索引 `wire_index` | 745 | 7,956 | 4,237,744 | 3,728 | — |
| 任務帳本 `ledger` | 0 | — | 無樣本，無法計算 | — | — |

病歷鏈每筆位元組（388 筆）：`step` 167 筆、平均 1,001.8、最大 1,677；`review` 平均 638.8；`prompt` 543.1；`trace_genesis` 508.2；`session_seen` 495.7；`session_closed` 599.4；`transcript` 790.6。每筆約 330 位元組是固定欄位（`stream_id` 64＋`prev_hash` 64＋`sig` 128 hex＋鍵名），所以短事件近一半是信封。

每次嘗試（以工作階段＋子 agent 分組；`review` 的 `平台:` 前綴去掉後與 `step`／`prompt` 同組）：39 組（每條鏈剛好一組），每組中位數 4,944 位元組、最小 2,587、最大 17,057；39 組合計 273,559 / 293,379（其餘是沒有工作階段欄位的 `trace_genesis` 等）。樣本都是很短的評測任務（每檔最多 20 筆），**不能外推到長工作階段**。repo 內沒有封印卷（`chain-NNNNNN.ndjson`）樣本。

blob 與鏈的比：39 條鏈裡只有 1 條附了 `objects/`（`tests/data/zeroconfig_s40c0_curl`）：鏈 11,986 位元組、blob 23 個共 13,001 位元組，引用到的 23/23 都在。其餘 38 條沒附 blob，**blob 占比無樣本，無法計算**。`docs/RETENTION.md` L74–83 引的本機數字（788.03 MB，活躍專案 6007 步占約 760 MB／21,030 個物件）是文件裡的實測紀錄，本次無法重現（不在 repo 內）。

`state.json` 39 份共 13,048 位元組。

### A6. 現有的檢視手段

| 手段 | 做到哪裡 | 位置 |
|---|---|---|
| `vacant trace show [--session] [--errors] [--tail N] [--json]` | 文字時間軸：步號、時間、行動者、工具、寫入或輸入預覽、耗時、旗標、錯誤預覽、缺口、finding、model_usage、restart | `trace/cli.py` L191–309 |
| `vacant trace verify / anchor / report / blame / actors / sources` | 驗鏈與物件、外部錨、追緝報告、行動者後果、值的來源 | `trace/cli.py` L312–746 |
| `vacant audit list/show/export` | 五種來源正規化成 `vacant-audit-record/1`（每筆＝一個專案／任務的摘要，不是事件流） | `audit_export.py`；`docs/AUDIT_RECORD_V1.md` |
| `vacant dashboard` | 本機網頁（127.0.0.1:7790、擋非本機 Host）：掛鉤狀態、每專案工作階段、最近 60 步、檢查、缺口、旗標、交件說明、鏈驗證；3 秒輪詢；`--json` | `statusboard.py` L44–47、L333–396、L467–470、L503–507、L594–710 |
| `vacant usage`、`vacant gc --dry-run` | 磁碟用量 | `cli.py` L848–850 |
| 舊生態 `vacant up` 面板 | 不屬產品路徑 | `dashboard.py` |

沒有的：子 agent 樹、訊息流、單步展開看原始 JSON／blob、SSE 推送、靜態 HTML 匯出。

---

## B. 設計提案

### B1. 解碼器

**原則**：輸入是現有紀錄（不改格式）；輸出是給人看的事件流，每一列都能指回原始紀錄。解碼器自己不簽、不寫回 `$VACANT_HOME`。

建議 schema（`vacant-decoded-event/1`，一列一個 JSON）：

| 欄位 | 意思 |
|---|---|
| `t_ms` | 事件時間（`ts_ms`） |
| `dur_ms` | 耗時（`step.wall_ms`；其他 null） |
| `who` | `{platform, session, agent, agent_type, model, model_claimed:bool}` |
| `parent` | 叫出這個 agent 的步（`spawned_by`）；查不到 null |
| `action` | 類別：`prompt / read / edit / shell / web / spawn / reply / denied / gap / check / usage / session / maintenance` |
| `object` | 對象：檔案路徑清單、指令首行、網址、子 agent id |
| `result` | `ok / error / denied / unknown`＋一行說明（`error_preview`） |
| `checks` | 關聯的驗收：最近的 `review`／`finding`／帳本 `decision` 的 seq |
| `flags` | `pre_missing, post_missing, writes_unknown, concurrent, delegated, unsigned` |
| `src` | `{file, line, seq, hash, kind}`——原始紀錄位置與該筆雜湊 |
| `blobs` | 可展開的 blob sha256（輸入、輸出、提示原文） |

`action` 由 `tool` 經 `trace/tools.py::tool_kind` 分類（已存在），再補 `Read→read`、`Edit/Write/apply_patch→edit`、`Bash→shell`、`WebFetch/curl→web`、`Task/Agent→spawn`。

現有型別對應：

| 現有 | 解碼成 | 缺欄位與最小改動 |
|---|---|---|
| `step` | 一列，action 依工具；`denied` 存在時 result=denied | 無（`wall_ms` 舊條目缺 → null） |
| `prompt` | action=prompt（`source=user/vacant do`）、reply（`subagent_result`）、message（`other_actor`）、spawn 的任務說明（`parent_agent`） | **需要改紀錄端**：`other_actor` 的寄件方 id 寫進 payload（`capture.py` 已解析，加一個欄位） |
| `session_seen`／`session_closed` | action=session | 無 |
| `unrecorded_change` | action=gap、who=null | 無 |
| `review`／`ended`／`nudge`／`finding`／`flag`／`consequence` | action=check | 無 |
| `model_usage` | action=usage，標「自報」 | 每步 token：**需要改紀錄端**，且多數平台只給回合層級，列為不做 |
| `transcript` | action=session，可展開逐字稿 blob | 無 |
| `coverage`／`volume_*`／`objects_evicted` | action=maintenance，預設收起 | 無 |
| `source_*`、`restart_receipt`、`checkpoint_restore` | action=check／maintenance | 無 |
| 帳本各型別 | 併入同一時間線，`src.kind=ledger` | 無 |
| `state.json.pending` | 「進行中」列，`flags=[unsigned]` | 無（只讀） |
| SubagentStart/Stop | 子 agent 生命週期 | **需要改紀錄端**：在 `Recorder.subagent_state`（L1053）同時 `_append` 一筆 `subagent`（`EVENT_TYPES` 加一型），payload `{actor, running, spawned_by}`；成本每個子 agent 兩筆約 1 KB |
| pi `link_child` 結果 | parent | **需要改紀錄端**：對到時 `_append` 一筆（同上型別），否則只在未簽的 state |

解碼成本：`Recorder.events()` 會讀整條鏈並對每筆重算雜湊（L1235–1240）；解碼器應自己串流讀行、只在「驗鏈」時重算，平常顯示用 `head.json`＋最後驗證結果。

### B2. 即時監控台（第二期的最小可行版本）

- **形式**：新子指令（例如 `vacant watch`），單一行程、只讀、只綁 127.0.0.1、沿用 `statusboard.py` 的 Host 檢查。純標準函式庫：`http.server.ThreadingHTTPServer`＋`text/event-stream`（SSE）；前端單一 HTML＋原生 JS，不引外部 CDN。
- **與既有 CLI 的關係**：解碼放成一個模組（`trace/decode.py`），`vacant trace show --decoded`、`vacant dashboard` 與 `vacant watch` 共用；`vacant dashboard` 不改語意（它的只讀測試 `tests/test_statusboard.py` 照舊）。也可以只在 `vacant dashboard` 加 `/api/stream`，由擁有者決定是否合併成一個指令。
- **tail 方式**：每專案記住 `(inode, offset)`；每 250–500 ms `stat` 一次（不用 inotify，維持零依賴）；只吃完整行；inode 換了就把舊卷讀完再切新檔；`state.json` 只在 mtime 變了才重讀。
- **畫面**：
  1. 正在跑的 agent 清單（`state.json.sessions` 未關閉＋`pending`＋`subagents.running`）
  2. 每個 agent 的時間軸（解碼後事件流，依 `who` 分泳道）
  3. 子 agent 樹（`parent` 欄位；拿不到的節點掛在「來源不明」）與訊息流（`prompt` 的 `parent_agent / subagent_result / other_actor`）
  4. 驗收結果（`review`、`finding`、帳本 `decision`）
  5. 鏈驗證狀態：啟動時全驗一次，之後每 N 筆或每 30 秒對新追加的部分驗（`Recorder.verify_since` L1332 已有）
  6. 點開任一列：原始 JSON 行、`src` 的 seq／hash、blob 內容（預設收起、先遮罩）
- **效能目標**（待第二期量）：一萬筆事件首次載入 ≤ 2 秒（解碼＋傳輸，不含全鏈驗章）；穩定時每秒 100 筆追加，瀏覽器端延遲 ≤ 1 秒；記憶體 ≤ 100 MB。全鏈驗章另計並顯示進度——每筆一次 Ed25519 驗章，一萬筆的耗時本次沒有量，**查不到**。

### B3. 紀錄小而不臃腫

**現在的體積來源**（依 A5 與 `docs/RETENTION.md`）：
1. blob：工具輸出（每筆上限 2 MiB）、工作區檔案快照（活躍專案保留，文件實測占大宗）、工作區索引（≥1000 檔改存差異，`recorder.py` L534–556）。
2. 鏈的固定欄位：每筆約 330 位元組，短事件約一半。
3. 未簽日誌（已有 2 MiB 截斷）。
4. 帳本整檔重寫：體積不膨脹，但寫入成本 O(n)。

**怎麼量**：本次的腳本就是基準；建議加成 CI 的唯讀報表（每次 release 對固定 fixture 跑一次，比較 `per_type.mean` 與每嘗試總位元組），超過門檻只報不擋。

**手段與對「竄改可察覺」的影響**：

| 手段 | 省多少 | 對竄改可察覺的影響 |
|---|---|---|
| 內容定址去重（已做） | 同內容只存一份 | 無：鏈上 sha256 綁內容，`Blobs.get` 讀時重算 |
| 輸出頭尾截留（例如前 8 KB＋後 8 KB，中段只留 sha256 與長度） | 輸出 blob 上限從 2 MiB 降到 16 KB | 鏈上要同時存「全文 sha256」與「截留片段 sha256」；被丟掉的中段**之後無法查核內容**，只能查核長度與雜湊——要在畫面上標「中段未保存」 |
| 封卷＋gzip（已做） | 冷卷壓縮 | 無：`sha256_prefix` 是未壓縮流的雜湊 |
| 封卷後把舊卷移到封存目錄、只留 `volume_seal` | 熱區變小 | 只要封存檔還在就可查核；移走後鏈仍驗得過到封印點，但該卷內容不可查 |
| 索引檔（`seq → 檔案,位移`、`session → seq 範圍`） | 不省空間，省讀取時間 | 索引不簽、可重建；讀到不一致就重建，不當作證據 |
| 縮短固定欄位（例如 `stream_id` 不逐筆重複） | 每筆約 64 位元組 | **要改簽章格式**（`logbook.py` 簽的是含 `stream_id` 的 canonical），舊鏈與歸檔 run 會失去可比性——不建議 |
| 刪被引用的 blob（已有明示開關） | 任意 | 刪前簽 `objects_evicted`，`verify --objects` 分得出「明示刪除」與「不見了」 |

### B4. 子 agent／多 agent 溝通要記什麼

要畫得出樹與訊息流，每個子 agent 最少要有：`id`、`type`、`parent_step`（叫它的那一步）、開始與結束時間、收到的任務文字（blob）、回報文字（blob）、結束原因。訊息要有：寄件方、收件方、時間、內容 blob、管道（task 回報／隊友訊息／跨工作階段）。

| 轉接層 | 現在拿得到 | 缺口 |
|---|---|---|
| Claude Code | 每步的 `agent_id`；SubagentStart/Stop（未上鏈）；子 agent 逐字稿；`<task-notification>` 回報；隊友／跨工作階段訊息（`other_actor`） | 生命週期與父步未上鏈（B1 的 `subagent` 事件可補）；寄件方未入 payload |
| Codex | 每步的 `agent_id`；SubagentStart/Stop（未上鏈）；rollout 逐字稿 | 同上；子 agent 回報文字查不到對應掛鉤 |
| OpenCode | 子 session＝子 agent（`parentID`） | 沒有開始／結束事件，只能用第一筆／最後一筆推估；回報文字查不到 |
| pi | 子行程＋`link_child` 對父呼叫 | 對不到就沒有父；父子對應未上鏈 |
| 多個主 agent 同時在一個工作區 | 每步的 `actor.session` 分得開；`concurrent_with` 標平行 | 主 agent 之間沒有訊息管道可看（除 Claude 的 `other_actor`） |

### B5. 風險與不做的事

- **不上傳**：只綁 127.0.0.1、不連外、不載外部資源；沒有分享按鈕。
- **不顯示金鑰**：解碼器不讀 `intake/keys/**`；`hookpolicy._protected` 已擋 agent 讀金鑰，監控台照同一份清單排除。
- **私有內容遮罩**：blob（提示原文、工具輸出、逐字稿）預設收起；展開前先遮罩常見憑證樣式（`sk-…`、`ghp_…`、`AKIA…`、`-----BEGIN … PRIVATE KEY-----`、`Authorization:` 標頭、`.env` 內容）與家目錄路徑（換成 `~`）；遮罩只在畫面上做，不改原始檔。
- **只讀**：沿用 `tests/test_statusboard.py` 的「`$VACANT_HOME` 逐位元不變」測法。
- **不把未簽的東西說成紀錄**：`state.json`、`events.jsonl`、`perf.jsonl` 在畫面上標「未簽、即時狀態」。
- **不把自報說成觀測**：`model`、`model_usage` 標「agent 自報」。
- **不做**：不改簽章格式、不記模型推理的逐 token 串流、不做遠端多人監看、不做每步 token 計價。
- **同一使用者的金鑰限制**照 `docs/AUDIT_RECORD_V1.md` L17–21 原文顯示，不淡化。

### B6. 分期

| 期 | 範圍 | 驗收條件 | 預估新增／改動檔案 |
|---|---|---|---|
| 一：解碼器＋靜態 HTML | `trace/decode.py`（純函式：鏈＋帳本＋state → 事件流）；`vacant trace show --decoded [--json]`；`vacant trace export --html FILE`（單一自含 HTML，不需伺服器） | 用 `tests/data/zeroconfig_s40c0_curl` 與 `ops/eval/evidence_20261008_091_container` 的 39 條鏈：每一筆原始事件都對應到一列或明示收起（筆數對得上）；每列 `src.hash` 等於原始行重算的雜湊；竄改一行後 HTML 標出驗證失敗的位置；全程 `$VACANT_HOME` 逐位元不變 | 新增 `vacant_network/trace/decode.py`、`vacant_network/trace/htmlexport.py`、`tests/test_trace_decode.py`；改 `trace/cli.py`（加子指令） |
| 二：即時 | `vacant watch`（或 `vacant dashboard` 加 `/api/stream`）：tail＋SSE＋增量驗章；進行中步驟（`state.json.pending`） | 假 agent 逐筆寫入時，瀏覽器 1 秒內出現；封卷換檔時不漏也不重複；半行不顯示；一萬筆首次載入 ≤ 2 秒（測試內量）；非本機 Host 回 403 | 新增 `vacant_network/watch.py`、`tests/test_watch.py`；改 `cli.py`（註冊）或 `statusboard.py` |
| 三：子 agent 訊息流 | 紀錄端加 `subagent` 事件（生命週期＋父步）、`prompt.other_actor` 帶寄件方；畫面加子 agent 樹與訊息泳道 | 依 `ops/accountability/e2e_*` 的子 agent 情境（Claude／Codex 平行子 agent、pi 子行程）：樹的父子關係與 `link_child`／`agent_id` 一致；對不到的子 agent 掛在「來源不明」，不猜 | 改 `trace/recorder.py`（`EVENT_TYPES`＋`subagent_state`／`link_child` 上鏈）、`trace/capture.py`（寄件方欄位）、`retention.py`（若新事件帶 blob 要進引用清單）、`audit_export.py`（認得新型別）；新增測試 |

---

## 不確定的事

1. 任務帳本 repo 內沒有樣本（找不到 `ledger_genesis`），帳本體積無法計算。
2. 39 條病歷鏈只有 1 條附 blob，blob 對鏈的比例無法一般化；樣本最長 20 筆，長工作階段的體積沒有量到。
3. pi／OpenCode 的模型回覆文字有沒有可封存的逐字稿路徑，本次沒查到對應程式碼。
4. Ed25519 逐筆驗章在一萬筆上的耗時沒有量。
5. `perf.jsonl` 有沒有被 `retention.py` 回收，本次沒查到。
6. `ops/redo/redo.py` 是實驗 harness；題目的「redo（vacant do）」本文以 `adapters/run.py` 的 `vacant do` 為產品路徑盤點，`ops/redo` 只列輸出格式。
