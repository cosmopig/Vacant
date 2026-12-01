# Gemma 31B 本機批 凍結後註記 01：infra_void 的處理（2026-12-01T09:36Z，開任何結果之前）

補充 `PREREG_PILOT_V_ADDENDUM_GEMMA31B_LOCAL.md`（`ed0ac1c69`）。決策方 vacant-hope 在開任何結果之前定下。

## 發生了什麼

09:31Z 本機 DNS 中斷約 2 分鐘。當時進行中的 8 通呼叫，在凍結執行器的 5 次連發重試裡全部失敗（本機轉發器回 HTTP 502），照預註冊記為 `infra_void`、回空字串、整批繼續。涉及的（臂, 案, 變體）：

| 臂 | 案 | 變體 |
|---|---|---|
| arm1_final_only | PV-014 | V1 |
| arm2_checklist_each_handoff | PV-014 | V1 |
| arm3_obligations | PV-014 | V1 |
| arm1_final_only | PV-015 | V2 |
| arm2_checklist_each_handoff | PV-015 | V2 |
| arm3_obligations | PV-015 | V2 |
| arm1_final_only | PV-016 | V2 |
| arm2_checklist_each_handoff | PV-016 | V2 |

共 8 通，涉及 3 個情境（PV-014、PV-015、PV-016）。交辦方抽這份清單時讀了 `calls.jsonl` 中這 8 列的 `arm`／`case_id`／`handoff`／`prompt_kind`／時間戳與 `expected.json` 的 `variant`，沒有讀任何回應內容、結果或分數。

## 決定

1. **主分析**照預註冊規則保留這 8 通（空字串照規則計）。
2. **敏感度分析**：凡是某個情境在任一臂有 `infra_void`，該情境就從所有牽涉到的配對比較中整個移除（不是只拿掉那一臂的那一格）；三臂的五類計數表也另列一份排除後的版本。本批就是排除 PV-014、PV-015、PV-016 三個情境。兩份都報。
3. **不補跑**這 8 通：補跑等於在規則外重抽。
4. 同一規則適用於主批（Qwen 9B）與 Qwen 27B 批，若它們也出現 `infra_void`。主批若超過 3 通，先報決策方再開結果。
5. 之後的主批與 27B 批改用第二版本機轉發器：連線層錯誤在轉發器內重試最多 600 秒，見註記 02。本批正在跑的轉發器沒有換，因為重啟會讓進行中的呼叫直接失敗。
