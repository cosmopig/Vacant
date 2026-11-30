# Vacant 紀錄 → OpenTelemetry GenAI span（互通示範，2026-11-30）

指令：`vacant trace export --otel FILE [--include-content]`（程式：`vacant_network/trace/otelexport.py`，
測試：`tests/test_trace_otel.py`）。輸入是解碼器（`vacant_network/trace/decode.py`）的結果，只讀；
輸出是本機的一個檔，不連網、不上傳。

## 查閱的規格

| 規格 | 版本 | 穩定度 | 查閱日期 |
|---|---|---|---|
| [OpenTelemetry GenAI semantic conventions](https://github.com/open-telemetry/semantic-conventions-genai)（[agent spans](https://github.com/open-telemetry/semantic-conventions-genai/blob/v0.1.0/docs/gen-ai/gen-ai-agent-spans.md)、[execute tool](https://github.com/open-telemetry/semantic-conventions-genai/blob/v0.1.0/docs/gen-ai/execute-tool.md)、[屬性登錄表](https://github.com/open-telemetry/semantic-conventions-genai/blob/v0.1.0/docs/registry/attributes/gen-ai.md)） | v0.1.0（第一個獨立版本；main 讀到 `81b5d43`，2026-11-25） | 文件與屬性全部是 **Development** | 2026-11-30 |
| [OTLP 規格與 JSON 編碼](https://github.com/open-telemetry/opentelemetry-proto/blob/main/docs/specification.md#json-protobuf-encoding) | opentelemetry-proto 1.11.1 | trace 部分 Stable | 2026-11-30 |
| [semantic-conventions](https://github.com/open-telemetry/semantic-conventions)（`error.type`、Recording errors） | v1.45.0 | `error.type` Stable | 2026-11-30 |

GenAI conventions 已經從主 repo 搬到獨立 repo；舊網址（opentelemetry.io 上的 gen-ai 頁）現在只寫「Moved」。
Development 代表欄位名稱還會改，這份匯出要跟著規格版本走（`vacant.semconv` 記在檔裡）。

用到的規格條文：

- `invoke_agent`（internal）：span 名稱 `invoke_agent {gen_ai.agent.name}`，沒有名字就 `invoke_agent`；kind INTERNAL；
  `gen_ai.operation.name` 必填；`gen_ai.agent.name` 有低基數的名字才填、不建議填框架預設值；
  `gen_ai.conversation.id` 有就填，**不要拿 UUID、trace id 或雜湊當替代值**。
- `execute_tool`：名稱 `execute_tool {gen_ai.tool.name}`；kind INTERNAL；`gen_ai.tool.name` 必填；
  `gen_ai.tool.call.id` 只在模型／供應端給了 id 時填；`gen_ai.tool.call.arguments`／`result` 是 Opt-In（可能有敏感資料）。
- OTLP/JSON：traceId 32 位十六進位、spanId 16 位十六進位（不是 base64）；int64 寫成十進位字串；enum 寫整數。

## 對應表

| Vacant | OTLP | 名稱／屬性 |
|---|---|---|
| 一個工作階段（`platform:session`） | 一個 trace，根 span | `vacant.session`（Vacant 自訂，不是 GenAI 操作）；`gen_ai.conversation.id`＝agent 自己的 session id |
| 沒有工作階段的列 | 另一個 trace，根 span | `vacant.project` |
| 回合（人的一個要求到交件） | span（根的子） | `invoke_agent`，`gen_ai.operation.name=invoke_agent`；`vacant.turn.*`、`vacant.check.*` 摘要 |
| `step`（一次工具呼叫） | span | `execute_tool {tool}`；`gen_ai.tool.name`、`gen_ai.tool.call.id`（掛鉤給的 `tool_use_id`／`toolCallId`）；時間＝結束時間往前推 `wall_ms` |
| 工具失敗／被擋 | span status ERROR | `error.type=_OTHER`／`vacant.denied` |
| 子 agent | span | `invoke_agent {agent_type}`、`gen_ai.agent.name=agent_type`、`vacant.agent.id`；父＝鏈上 `prompt.spawned_by` 指的那個 `execute_tool`（`vacant.parent.resolved=true`、`via=prompt.spawned_by`）；對不到掛回合下（`resolved=false`、`via=turn_fallback`） |
| 人的要求（prompt） | span event | `vacant.request`；內容只放 `vacant.prompt.sha256`／`.bytes` |
| 驗收退回（review continue） | span event | `vacant.check.sent_back`；`vacant.check.round`、`findings.count`、`finding_ids` |
| 放行交件（review allow） | span event | `vacant.check.delivered`；`vacant.check.left_open.count`、`resolved.count`、`mode` |
| Vacant 回饋給 agent 的訊息 | span event | `vacant.feedback` |
| finding／flag／沒被解釋的改動 | span event | `vacant.finding`／`vacant.flag`／`vacant.gap.unrecorded_change` |
| 工作階段結束、逐字稿封存 | span event | `vacant.session_closed`／`vacant.transcript` |
| 退回後的下一個回合（`after_sendback_of`） | span link | 指向前一個回合 span，`vacant.link.reason=after_sendback_of` |
| 每一列的出處 | 每個 span／event 的屬性 | `vacant.src.seq`、`vacant.src.sha256`（原始行雜湊）、`vacant.src.bytes`、`vacant.src.file`／`line`、`vacant.src.verify` |
| 每一步的位元組數 | step span 屬性 | `vacant.input.bytes`／`vacant.output.bytes`＋`.sha256`；物件庫裡沒有就 `.available=false`、不填長度 |
| 鏈驗證結論 | 檔案頂層 `vacant.chain`＋resource 屬性 | `vacant.chain.ok`、`summary`、`entries_verified`、`first_bad.{seq,file,line,reason}` |
| 被解碼器收起的維護列 | 不匯出 | 只計數：`vacant.counts.collapsed_not_exported` |

對帳：`rows_as_spans`（step 數）＋`rows_as_span_events`＝解碼列數（`counts.rows`）；總 span 數＝step 數＋結構 span
（工作階段、回合、子 agent）。測試逐一比對每個 span／event 的 `vacant.src.sha256` 與解碼列。

內容政策：預設不放提示文字、指令、工具輸入／輸出、檔案路徑、finding 說明——只有雜湊與位元組數。
`--include-content` 才放 `decode.mask` 遮罩後的內容（`gen_ai.tool.call.arguments`／`result`、`vacant.prompt.text`、
`vacant.reads`／`writes`、`vacant.check.findings`）。遮罩是樣式比對，不是完整的機密偵測。

檔案格式：一行一份 `ExportTraceServiceRequest`（collector 的 `otlpjsonfile` receiver 吃 JSON Lines），
頂層多一個 `vacant` 物件。標準 protobuf JSON 解析器若設成拒絕未知欄位，要先拿掉這個物件；
collector 0.166.0 的 `otlpjsonfile` 實測直接收下。

## OTel 表達不了（或表達得不完整）的 Vacant 語意

- **「被退回後改好再交」**：OTel 沒有「驗收」這個概念。退回與放行只能放成 span event＋`vacant.*` 屬性；
  哪幾步是為了修哪一條 finding、修好之後同一條主張重跑翻轉，這個因果關係沒有標準欄位。
  跨回合的「退回後下一個回合」用 span link 表示，一般檢視器只會顯示成一條連結，不會解讀。
- **驗收沒過不是錯誤**：OTel 的 span status 是操作有沒有失敗。驗收退回／交件時仍有沒過的項目，我們沒有標成 ERROR
  （不然檢視器會把「被查出問題」跟「工具壞掉」混在一起）；要看驗收結果得看 `vacant.check.*`。
- **簽章鏈不跟著過去**：OTLP 沒有簽章欄位。匯出檔是簽章鏈的投影，任何拿到檔的人都能改 span 而不留痕；
  OTLP 端不是竄改可察覺的。要查核仍要回到原始卷檔跑 `vacant trace verify`，再用 `vacant.src.sha256` 對回那一行。
  「同一使用者金鑰限制」原文也放在頂層 `vacant.chain.same_user_key_limit`。
- **缺口不歸給任何人**：`unrecorded_change` 在 OTel 裡只能掛在某個 span 底下；我們掛在它所在的回合（或工作階段根），
  掛在哪裡不代表是誰做的。
- **「不知道」與「沒有」**：`post_missing`（沒看到工具結束）、`writes_unknown` 只能放在 `vacant.flags`；
  OTel 沒有「結果未知」的 status（UNSET 的意思是沒設定）。
- **子 agent 的父子關係**：規格的「agent as a tool」細則（`gen_ai.execute_tool.transfer`）說轉交給另一個 agent 時不要再多報 span；
  我們保留 `execute_tool Task` 與它底下的 `invoke_agent` 兩層，因為子 agent 自己的工具呼叫要有地方掛。
- **模型名稱**：鏈上的模型 id 是 agent 自報的，放在 `vacant.agent.model.claimed`，不填 `gen_ai.request.model`／`gen_ai.provider.name`。
  `model_usage`（被收起的列）的 token 數沒有轉成 `gen_ai.usage.*`。
- **回合 span 沒有 `gen_ai.agent.name`**：主 agent 沒有應用程式給的低基數名字，平台名（claude、codex…）屬於框架預設值，規格不建議填。
- **`gen_ai.tool.type`** 沒填：agent 內建工具（Read、Bash）算 function 還是 extension，規格沒有對應的說明。

## 實際送進收件端（本機 Docker）

做了：`arizephoenix/phoenix:latest`（v22.1.0）＋`otel/opentelemetry-collector-contrib:latest`（0.166.0），
都在本機、Phoenix 只綁 127.0.0.1。collector 用 `otlpjsonfile` receiver 讀匯出檔，再用 `otlphttp`（protobuf）送給 Phoenix：

```yaml
receivers:
  otlpjsonfile: {include: ["/in/*.json"], start_at: beginning}
exporters:
  otlphttp: {endpoint: "http://phoenix:6006", encoding: proto}
service:
  pipelines: {traces: {receivers: [otlpjsonfile], exporters: [otlphttp]}}
```

- Phoenix v22.1.0 預設開啟登入驗證，第一次送出得到 HTTP 401；本機示範用 `PHOENIX_ENABLE_AUTH=false`
  （另外 `PHOENIX_TELEMETRY_ENABLED=false`）重開後，`POST /v1/traces` 回 200。
- 送了兩個檔：repo 內 pi fixture（`tests/data/zeroconfig_s40c0_curl`，11 spans）與測試用的「退回後改好」情境
  ＋一個叫兩個子 agent 的回合（12 spans）。Phoenix 的 REST API 讀回 23 個 span，樹如下（kind 是 Phoenix 依
  `gen_ai.operation.name` 判讀的）：

```
vacant.session                         (unknown)
  invoke_agent                         (agent)   events: vacant.request, vacant.check.sent_back, vacant.check.delivered
    execute_tool Write / Read / Bash / Write   (tool)
  invoke_agent                         (agent)   events: vacant.request
    execute_tool Task                  (tool)
      invoke_agent Explore             (agent)   ← 鏈上 spawned_by 對得到
        execute_tool Read              (tool)
    invoke_agent Plan                  (agent)   ← 對不到，掛回合下，vacant.parent.resolved=false
      execute_tool Read                (tool)
```

- Phoenix 把 `gen_ai.conversation.id` 讀成 session（「Sessions 2」）；`vacant.session` 根 span 顯示成 unknown kind。
- 沒做：Langfuse、Datadog、Jaeger 沒試；Phoenix 只看了 trace 樹與 event 清單，沒有試它的評估或查詢功能。

## 沒做到的事

- 只示範離線檔＋本機 collector；`vacant` 本身沒有任何送出功能（刻意不做）。
- 規格是 Development：欄位名改了，這份對應要跟著改；目前沒有自動比對規格版本的檢查。
- 沒有把 `model_usage` 轉成 `gen_ai.usage.*`，沒有 `gen_ai.provider.name`／`gen_ai.request.model`。
- `--include-content` 的內容沒有長度上限（大檔輸出會很大）。
- `state.json`（未簽章）的子 agent 關係刻意不用，所以 pi 這類靠狀態連起來的子 agent 會落在 `turn_fallback`。
- 沒有反向匯入（OTLP → Vacant），也沒有用 OTLP 檔做任何驗證。
