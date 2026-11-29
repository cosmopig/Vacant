# Agent 工具輸出截尾查證（2026-11-29）

本報告只查證既有事實；不改 agent 原始碼，也不建議修改 pi 原始碼。查閱日期均為 2026-11-29。外部原始碼連結釘到具體 commit；Claude Code 無公開原始碼，改用官方文件。

## 0. 一句結論

pi 0.87.1 的 `bash` 工具固定以「最後 2,000 行或 50 KiB（51,200 bytes），先到先截」保留**尾端**；沒有查到可直接調整上限的設定檔欄位、環境變數或命令列參數。它會把完整輸出寫進暫存檔，並在回給模型的截尾訊息附上路徑；正當的不改碼做法是利用這個檔案再用 `read` 分頁，或在命令端先篩選／切分輸出。pi 的 extension 介面能註冊同名工具而整個取代內建工具，但這已經是改變 agent 原生行為，不是單純設定上限。

## 1. pi 的上游、套件名稱與 0.87.1 的截尾位置

### 事實

- 上游 repo 是 `earendil-works/pi`；npm 套件是 `@earendil-works/pi-coding-agent`，0.87.1 的 `bin.pi` 指向 `dist/bundle/cli.js`。出處：`package.json` [L2-L10](https://github.com/earendil-works/pi/blob/f07218c4d4bbc12bef056a7058c3dd49dfe41abe/packages/coding-agent/package.json#L2-L10) 與 [repository 欄位](https://github.com/earendil-works/pi/blob/f07218c4d4bbc12bef056a7058c3dd49dfe41abe/packages/coding-agent/package.json#L99-L103)。
- 共用截尾常數在 `packages/coding-agent/src/core/tools/truncate.ts`：`DEFAULT_MAX_LINES = 2000`、`DEFAULT_MAX_BYTES = 50 * 1024`。出處：[truncate.ts L11-L12](https://github.com/earendil-works/pi/blob/f07218c4d4bbc12bef056a7058c3dd49dfe41abe/packages/coding-agent/src/core/tools/truncate.ts#L11-L12)。
- `truncateHead` 保留開頭，註解明寫適合讀檔；`truncateTail` 保留尾端，註解明寫適合 bash 輸出，因為錯誤與最終結果通常在尾端。出處：[truncate.ts L71-L80](https://github.com/earendil-works/pi/blob/f07218c4d4bbc12bef056a7058c3dd49dfe41abe/packages/coding-agent/src/core/tools/truncate.ts#L71-L80)、[L162-L170](https://github.com/earendil-works/pi/blob/f07218c4d4bbc12bef056a7058c3dd49dfe41abe/packages/coding-agent/src/core/tools/truncate.ts#L162-L170)。
- `bash` 工具描述直接告訴模型：輸出截成最後 2,000 行或 50 KB，先到先截；若截斷，完整輸出存到暫存檔。出處：[bash.ts L237-L240](https://github.com/earendil-works/pi/blob/f07218c4d4bbc12bef056a7058c3dd49dfe41abe/packages/coding-agent/src/core/tools/bash.ts#L237-L240)。
- `bash` 實際經由 `OutputAccumulator.snapshot()` 呼叫 `truncateTail`；`details` 會帶 `truncation` 與 `fullOutputPath`。出處：[output-accumulator.ts L91-L118](https://github.com/earendil-works/pi/blob/f07218c4d4bbc12bef056a7058c3dd49dfe41abe/packages/coding-agent/src/core/tools/output-accumulator.ts#L91-L118)、[bash.ts L321-L338](https://github.com/earendil-works/pi/blob/f07218c4d4bbc12bef056a7058c3dd49dfe41abe/packages/coding-agent/src/core/tools/bash.ts#L321-L338)。
- `read` 也是 2,000 行或 50 KiB，但方向相反：保留**開頭**；工具描述明確說大檔用 `offset`／`limit` 分頁，要讀完整檔就繼續用 `offset`。出處：[read.ts L14-L18](https://github.com/earendil-works/pi/blob/f07218c4d4bbc12bef056a7058c3dd49dfe41abe/packages/coding-agent/src/core/tools/read.ts#L14-L18)、[L73-L80](https://github.com/earendil-works/pi/blob/f07218c4d4bbc12bef056a7058c3dd49dfe41abe/packages/coding-agent/src/core/tools/read.ts#L73-L80)、[L155-L172](https://github.com/earendil-works/pi/blob/f07218c4d4bbc12bef056a7058c3dd49dfe41abe/packages/coding-agent/src/core/tools/read.ts#L155-L172)。

與 Vacant 內既有觀察相符：`ops/redo/audit/repair_pilot_plan_20261129/smoke_token_asymmetry.md` 記錄 pi `bash` 的 `maxBytes=51200`、`truncatedBy="bytes"`，且去頭留尾。

## 2. pi 的上限能不能由使用者改

### 事實

- 我讀了 0.87.1 的 `Settings` interface；其中有 `shellPath`、`shellCommandPrefix`、`defaultTools`、extension／skill 路徑等欄位，但沒有工具輸出行數或 byte 上限欄位。出處：[settings-manager.ts L110-L163](https://github.com/earendil-works/pi/blob/f07218c4d4bbc12bef056a7058c3dd49dfe41abe/packages/coding-agent/src/core/settings-manager.ts#L110-L163)。
- 我讀了 0.87.1 CLI 參數解析與 help；有 `--tools`、`--exclude-tools`、`--extension` 等，但沒有截尾上限參數。出處：[args.ts L91-L200](https://github.com/earendil-works/pi/blob/f07218c4d4bbc12bef056a7058c3dd49dfe41abe/packages/coding-agent/src/cli/args.ts#L91-L200)、[help 文字 L312-L333](https://github.com/earendil-works/pi/blob/f07218c4d4bbc12bef056a7058c3dd49dfe41abe/packages/coding-agent/src/cli/args.ts#L312-L333)。
- `createBashTool` 的公開選項是 `operations`、`commandPrefix`、`shellPath`、`exposeSessionEnvironment`、`spawnHook`；沒有 `maxBytes` 或 `maxLines`。出處：[bash.ts L198-L209](https://github.com/earendil-works/pi/blob/f07218c4d4bbc12bef056a7058c3dd49dfe41abe/packages/coding-agent/src/core/tools/bash.ts#L198-L209)。
- extension API 有 `registerTool`；官方例子明寫「registerTool() with the same name as a built-in replaces it entirely」。出處：[types.ts L1421-L1428](https://github.com/earendil-works/pi/blob/f07218c4d4bbc12bef056a7058c3dd49dfe41abe/packages/coding-agent/src/core/extensions/types.ts#L1421-L1428)、[built-in-tool-renderer.ts L13-L18](https://github.com/earendil-works/pi/blob/f07218c4d4bbc12bef056a7058c3dd49dfe41abe/packages/coding-agent/examples/extensions/built-in-tool-renderer.ts#L13-L18)、[tool-override.ts L1-L20](https://github.com/earendil-works/pi/blob/f07218c4d4bbc12bef056a7058c3dd49dfe41abe/packages/coding-agent/examples/extensions/tool-override.ts#L1-L20)。

### 判斷

沒有查到 0.87.1 的官方設定檔欄位、環境變數或 CLI 參數能直接調整 `bash` 的 50 KiB／2,000 行上限。extension 可以用同名工具整個取代 `bash` 或 `read`，也能包一層改寫行為；但這不是「調整原生上限」，而是替換工具實作，會改變 agent 原生行為。這個判斷的搜尋範圍是 0.87.1 的 `settings-manager.ts`、`cli/args.ts`、`core/tools`、`core/extensions` 與官方 examples。

## 3. pi 截斷時回給模型的訊息

`bash` 會在截尾內容後附加行號範圍與完整輸出檔路徑，例如：

- 行數截斷：`[Showing lines X-Y of Z. Full output: /tmp/pi-bash-...log]`
- byte 截斷：`[Showing lines X-Y of Z (50.0KB limit). Full output: /tmp/pi-bash-...log]`
- 單行超長：`[Showing last 50.0KB of line N (line is X). Full output: ...]`

出處：[bash.ts L321-L338](https://github.com/earendil-works/pi/blob/f07218c4d4bbc12bef056a7058c3dd49dfe41abe/packages/coding-agent/src/core/tools/bash.ts#L321-L338)。上游設計 issue #134 也列出同樣格式，並說 0.13.2 起所有工具採一致截尾與 actionable notices。出處：[issue #134](https://github.com/earendil-works/pi/issues/134)、[Pi 0.13.2 changelog](https://pi.dev/changelog/releases/0.13.2)。

因此模型**有被告知被截斷，也拿到完整輸出檔路徑**；但 0.87.1 的訊息沒有進一步教它「請用 read 的 offset 分頁讀這個檔」。`read` 自己的截尾訊息則明確給 `Use offset=N to continue`。出處：[read.ts L163-L172](https://github.com/earendil-works/pi/blob/f07218c4d4bbc12bef056a7058c3dd49dfe41abe/packages/coding-agent/src/core/tools/read.ts#L163-L172)。

## 4. pi 官方建議的大輸出讀法

### 事實

- `bash` 的工具描述說：截斷時完整輸出會存到暫存檔。出處同上：[bash.ts L237-L240](https://github.com/earendil-works/pi/blob/f07218c4d4bbc12bef056a7058c3dd49dfe41abe/packages/coding-agent/src/core/tools/bash.ts#L237-L240)。
- `read` 的工具描述說：大檔用 `offset`／`limit`，需要完整檔時繼續用 `offset` 直到讀完。出處：[read.ts L73-L80](https://github.com/earendil-works/pi/blob/f07218c4d4bbc12bef056a7058c3dd49dfe41abe/packages/coding-agent/src/core/tools/read.ts#L73-L80)。
- `read` 的系統提示片段也要求用 `read` 看檔，而不是 `cat` 或 `sed`。出處：[read.ts L20-L23](https://github.com/earendil-works/pi/blob/f07218c4d4bbc12bef056a7058c3dd49dfe41abe/packages/coding-agent/src/core/tools/read.ts#L20-L23)。

### 判斷

官方設計的主路徑是：`bash` 大輸出先落到完整暫存檔，模型若要更多內容，再用 `read` 分頁讀；或在命令端先用 `grep`／`sed`／`head`／`tail` 篩出需要的部分。它不是把整個長輸出無上限塞進上下文。

## 5. pi 0.87.1 之後有沒有改過

### 事實

- 0.99.0 changelog：`bash`／`powershell` 給 codemode 程式的 structured result 改成最多 1 MiB，並附 `truncated`、`full_output_path`；但同一句仍說模型面對面的上限是 2,000 行或 50 KB。出處：[Pi 0.99.0 changelog](https://pi.dev/changelog/releases/0.99.0)。
- 1.7.0（2026-11-27 附近最新 changelog 列出的版本）源碼仍是 `DEFAULT_MAX_BYTES = 50 * 1024`，`bash` 描述仍是「last 2000 lines or 50KB」。出處：[v1.7.0 truncate.ts L11-L12](https://github.com/earendil-works/pi/blob/fb0fe823539f6d04850f6e34748c01f01f212e1f/packages/coding-agent/src/core/tools/truncate.ts#L11-L12)、[v1.7.0 bash.ts L288](https://github.com/earendil-works/pi/blob/fb0fe823539f6d04850f6e34748c01f01f212e1f/packages/coding-agent/src/core/tools/bash.ts#L288)。
- 之後有多個修邊界案例的 PR，例如 2026-11-20 的 #12355 修「超長行後面跟空白行時模型看不到內容」，但 PR 文未說改上限或可設定。出處：[PR #12355](https://github.com/earendil-works/pi/pull/12355)。
- 1.5.1 與 1.6.1 changelog 也有截尾通知／暫存檔相關修正，但同樣不是新增使用者可調上限。出處：[Pi changelog](https://pi.dev/changelog)。

### 判斷

0.87.1 之後有修正截尾通知與structured output 保存方式，但我沒有查到模型面對面的 `bash` 上限被改成可設定。1.7.0 源碼仍顯示同一組預設上限。

## 6. Claude Code、OpenCode、Codex CLI 對照

| agent | 查到的模型可見上限 | 保留哪一端 | 完整輸出 | 使用者能不能設定 |
|---|---|---|---|---|
| Claude Code | 成功命令預設約 30,000 chars inline；失敗命令約 10,000 chars | 成功超過上限時官方文件說 inline 檔案路徑＋最多前 2,000 chars preview；失敗是 head-and-tail excerpt | 成功命令存到 session 目錄檔案，檔案本身超過 64 MiB 才截；失敗沒有檔案路徑 | **可以**：`bashOutputMaxChars` 設定檔欄位；`BASH_MAX_OUTPUT_LENGTH` 環境變數（預設 30,000、最大 150,000；設定檔欄位優先） |
| OpenCode（anomalyco/opencode，dev commit `1564bd56`，2026-11-29） | 一般工具結果預設 2,000 行或 50 KiB；shell 也讀同一組 `tool_output` 上限 | 一般工具結果保留**開頭**；shell 完成輸出保留**尾端**最後行視窗 | 完整輸出存到受管檔案並回傳路徑 | **可以**：`tool_output.max_lines`、`tool_output.max_bytes` |
| Codex CLI（openai/codex，commit `8b2a4a40`，2026-11-29） | `exec_command`/`write_stdin` 工具參數 `max_output_tokens` 預設 10,000 tokens；底層輸出捕捉 cap 1 MiB | 中間省略，保留**開頭與尾端** | 查到的模型回傳是截斷後文字；未查到自動給模型完整輸出檔路徑 | **每個工具呼叫可由模型用參數調整，但更大請求會受 policy cap；未查到使用者設定檔欄位** |

### Claude Code 出處

- 官方 Tools reference：成功命令 inline 約 30,000 chars；超過後給 session 目錄中的檔案路徑與最多前 2,000 chars preview，Claude 需要時再讀或搜檔。失敗命令 inline 約 10,000 chars，head-and-tail excerpt，無檔案路徑。命令輸出工作檔超過 5 GB 會被停止。出處：[Claude Code Tools reference — Output limits](https://code.claude.com/docs/en/tools-reference#output-limits)。
- 官方 Settings reference 索引列出 `bashOutputMaxChars`：「Set how much of a successful command's output Claude receives inline」，scope 是 Any file。出處：[Claude Code Settings reference](https://code.claude.com/docs/en/settings-reference)。
- 官方 Environment variables：`BASH_MAX_OUTPUT_LENGTH` 是 bash output 讀回 command result 的最大字元數，預設 30,000、最大 150,000；若設定 `bashOutputMaxChars`，此環境變數被忽略。出處：[Claude Code environment variables](https://code.claude.com/docs/en/env-vars)。

### OpenCode 出處

- 當前 schema：`Config.ToolOutput` 只有 `max_lines` 與 `max_bytes` 兩個正整數選項。出處：[tool-output.ts L6-L8](https://github.com/anomalyco/opencode/blob/1564bd56ea7e733e98f5a017aa9eb63d92e9f472/packages/schema/src/config/tool-output.ts#L6-L8)。
- 預設值是 `MAX_LINES = 2_000`、`MAX_BYTES = 50 * 1024`；一般工具結果超過任一上限時，程式用 `text.slice(0, end)` 保留開頭，寫完整輸出到受管檔案，marker 說 `full output saved to <path>`。出處：[tool-output.ts L13-L16](https://github.com/anomalyco/opencode/blob/1564bd56ea7e733e98f5a017aa9eb63d92e9f472/packages/core/src/tool-output.ts#L13-L16)、[L96-L124](https://github.com/anomalyco/opencode/blob/1564bd56ea7e733e98f5a017aa9eb63d92e9f472/packages/core/src/tool-output.ts#L96-L124)、[L147-L151](https://github.com/anomalyco/opencode/blob/1564bd56ea7e733e98f5a017aa9eb63d92e9f472/packages/core/src/tool-output.ts#L147-L151)。
- 設定 plugin 把 `tool_output.max_lines`／`max_bytes` 寫進 runtime editor。出處：[config/plugin/tool-output.ts L15-L21](https://github.com/anomalyco/opencode/blob/1564bd56ea7e733e98f5a017aa9eb63d92e9f472/packages/core/src/config/plugin/tool-output.ts#L15-L21)。
- 官方 config 文件有 `tool_output` 例子：`max_lines: 2000`、`max_bytes: 51200`。出處：[config.mdx L305-L315](https://github.com/anomalyco/opencode/blob/1564bd56ea7e733e98f5a017aa9eb63d92e9f472/services/site/src/docs/content/config.mdx#L305-L315)、[OpenCode config docs](https://opencode.ai/docs/config/)。
- shell 完成結果使用同一組上限，但從檔案尾端取 window；超過時顯示最後幾行並附 `full output saved to <path>`。出處：[shell.ts L900-L950](https://github.com/anomalyco/opencode/blob/1564bd56ea7e733e98f5a017aa9eb63d92e9f472/packages/core/src/shell.ts#L900-L950)。
- 官方 tools 文件也說 shell 大輸出會縮短，完整輸出保留在 managed file。出處：[OpenCode tools docs](https://opencode.ai/docs/tools/)。

注意：這裡查的是 2026-11-29 的 `anomalyco/opencode` dev branch。舊 `opencode-ai/opencode` Go repo 已封存且行為不同；不要把兩者混為一談。

### Codex CLI 出處

- `exec_command` 與 `write_stdin` schema 都有 `max_output_tokens`，描述是「Output token budget. Defaults to 10000 tokens; larger requests may be capped by policy.」出處：[shell_spec.rs L39-L42](https://github.com/openai/codex/blob/8b2a4a40a9fd10b7371ceaaf4d9b3d2cdcdef4df/codex-rs/core/src/tools/handlers/shell_spec.rs#L39-L42)、[L118-L121](https://github.com/openai/codex/blob/8b2a4a40a9fd10b7371ceaaf4d9b3d2cdcdef4df/codex-rs/core/src/tools/handlers/shell_spec.rs#L118-L121)。
- 預設常數：`DEFAULT_MAX_OUTPUT_TOKENS = 10_000`、unified exec capture `1 MiB`。出處：[unified_exec/mod.rs L75-L77](https://github.com/openai/codex/blob/8b2a4a40a9fd10b7371ceaaf4d9b3d2cdcdef4df/codex-rs/core/src/unified_exec/mod.rs#L75-L77)、[pty/src/lib.rs L25](https://github.com/openai/codex/blob/8b2a4a40a9fd10b7371ceaaf4d9b3d2cdcdef4df/codex-rs/utils/pty/src/lib.rs#L25)。
- 截斷函式 byte 模式走 `truncate_middle_chars`；token 模式走 `plan_token_truncation`。後者的註解與實作是保留 prefix 與 suffix、中間放 marker。出處：[output-truncation/src/lib.rs L81-L96](https://github.com/openai/codex/blob/8b2a4a40a9fd10b7371ceaaf4d9b3d2cdcdef4df/codex-rs/utils/output-truncation/src/lib.rs#L81-L96)、[string/src/truncate.rs L28-L55](https://github.com/openai/codex/blob/8b2a4a40a9fd10b7371ceaaf4d9b3d2cdcdef4df/codex-rs/utils/string/src/truncate.rs#L28-L55)。
- 執行結果的實際 policy 取模型請求的 `max_output_tokens` 與模型 truncation policy 中較小者。出處：[tools/context.rs L557-L563](https://github.com/openai/codex/blob/8b2a4a40a9fd10b7371ceaaf4d9b3d2cdcdef4df/codex-rs/core/src/tools/context.rs#L557-L563)。

我沒有查到 Codex CLI 使用者設定檔能直接調整這個 shell 工具上限；`max_output_tokens` 是工具呼叫參數，不是使用者偏好設定。

## 7. 不修改 agent 原始碼、且盡量不改平常用法的正當做法

1. **讓 `bash` 的既有暫存檔發揮作用：再用 `read` 分頁讀完整檔。** 這是 pi 工具描述本身設計的路徑；不改 pi，也不需要 extension。對 Vacant 的長 HTML 問題，頁首可用 `read <full-output-path> offset=1 limit=...` 讀到。它不改工具上限或截尾方向，但模型必須真的採取這個下一步；若我們在 prompt 或 skill 明確教他這樣做，就已是實驗介入，和先前無介入批次的原生行為不可直接混為同一臂。
2. **命令端先投影或切片**：例如只抓取表格附近、先轉純文字、用 `sed -n`／`head`／`grep` 取得目的範圍。這是使用者本來就會下的 shell 命令，不改 agent；但輸入給模型的資訊形狀改變了，若由我們提示固定這樣做，實驗上仍不是原生行為。
3. **先把長頁保存成檔，再用 `read` 的 `offset`／`limit` 分頁**：完全符合 pi 的 read 設計；和上一項一樣，若由框架或提示強制，就和「agent 自己決定怎麼抓」不同。
4. **把資料源預先轉成較小、較可讀的純文字或分段頁**：不改 agent，但改變任務環境與材料；只能當新實驗條件，不能和 raw HTML 批次直接比較原生能力。
5. **用 pi extension 註冊同名 `bash`／`read` 工具或包一層行為**：官方支援，但這是替換／包裝工具，不是單純設定；會改變原生行為，若要與先前批次比較，應視為不同實驗條件。
6. **改用可設定上限的 agent 或提高其上限**（例如 OpenCode `tool_output`、Claude Code `bashOutputMaxChars`）：這不是 pi 的修正，而是換 agent／換設定；同樣不能視為 pi 原生行為。
7. **只靠 `shellCommandPrefix` 改寫命令環境**：pi 有這個設定，但它不能調整截尾上限。用它偷偷重定義 `curl` 或加固定管線會是隱蔽的行為改變，不建議當「正當且不改變用法」的方案。

## 8. 不確定或查不到的地方

- Claude Code 沒有公開原始碼；本報告只引用官方文件，未驗證實際二進位在所有版本中的行為。官方文件沒有在工具頁明寫 `bashOutputMaxChars` 可接受的範圍；環境變數頁只寫 `BASH_MAX_OUTPUT_LENGTH` 最大 150,000。
- Codex CLI 的模型級 `truncation_policy` 來源與使用者是否可自訂，這次沒有查清楚；只確認工具 schema 的預設 10,000 tokens、保留兩端、以及實際取較小 policy。
- pi 的 changelog 很多，本報告用關鍵字查了 truncation／bash output 相關條目與 1.7.0 源碼；可能漏掉未用這些字眼的設定型改動，但在 1.7.0 源碼仍未看到設定入口。
- OpenCode dev branch 是移動目標；本報告釘的是 2026-11-29 的 commit `1564bd56ea7e733e98f5a017aa9eb63d92e9f472`，不代表已發布 release 全部相同。
