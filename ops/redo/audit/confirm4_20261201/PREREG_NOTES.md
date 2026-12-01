# confirm4 預註冊補充：PyPI vacant-network 0.9.2

狀態：預註冊補充已完成；本批尚未發射、未呼叫任何真模型端點、未更換模型。

## 1. 範圍

confirm4 是 PyPI 上 `vacant-network==0.9.2` wheel 自己的確認批準備包：兩份預註冊計畫、freeze 產生器、發射前檢查與發射指令。本文與計畫都在第一通模型呼叫之前寫入並提交；本準備工作**沒有發射、沒有呼叫真模型端點、沒有更換模型**。

兩個 run root 只供交辦方使用：`~/dev/ops/redo_runs/confirm4_1003` 與 `~/dev/ops/redo_runs/confirm4_1004`。兩台各自判 state，不合併成一個 p 值。

這是同一份 34 題 polyglot_py 的再一次重複量測，**不是新題目上的證據**；即使兩台都 EFFECTIVE，也只能講 PyPI 0.9.2 在這批題、這個模型與這些機器上的複製，不得提高泛化主張。

## 2. PyPI wheel 核對

2026-12-01 準備時執行 `pip download vacant-network==0.9.2 --no-deps`，下載檔：

- filename：`vacant_network-0.9.2-py3-none-any.whl`
- sha256：`e2a793b2259a89956e7aea87424a54425a77ea1706dc676a63799732e756a2e8`
- 核對結果：與交辦指定的 PyPI wheel sha256 **完全相同**。
- 對照：confirm2 量的本機打包 wheel 是 `37005ec2aa91af874f6697d7ea55434ba6889c5e116ad9de05eb06aca7d4ac2c`；兩者不是同一個檔。

安裝：建立新的隔離 venv `~/dev/ops/pypi_0.9.2_venv`，先核對上述 wheel sha256，再從該 wheel 安裝；依賴由 pip 照 wheel metadata 解析。安裝後記錄：

```text
$ vacant --version
vacant 0.9.2

$ pip show vacant-network（節錄；Location 為操作者本機路徑，不進 repo）
Name: vacant-network
Version: 0.9.2
Requires: cryptography, jsonschema, mcp
```


## 3. 與 confirm2 的逐欄差異

基準：`ops/redo/plans/confirm2_vacantdo_rel092_pi_gemma12b_1004.json`。兩份 confirm4 計畫先由 confirm2 複製，再只做下表修改。

| 欄位／面向 | confirm4_1003 | confirm4_1004 | 與 confirm2 的關係 |
|---|---|---|---|
| `id` | `confirm4_vacantdo_pypi092_pi_gemma12b_1003` | `confirm4_vacantdo_pypi092_pi_gemma12b_1004` | 只改批名 |
| `providers` | `lms1003` / `lms1003nothink` / `gemma-4-12b-it-qat` / `jobs: 2`（照 confirm1） | `lms1004` / `lms1004nothink` / `gemma-4-12b-it-qat` / `jobs: 1` | 1004 與 confirm2 相同；1003 只取 confirm1 的 provider 與 jobs |
| `seed` | `20261131` | `20261131` | 未改 |
| `tasks` / `reps` | polyglot Python 34 題 × 5 | 同左 | 逐字相同 |
| `pair` / 時限 | A 1800 秒；P 外層 1900、`--timeout 1800`、`--attempt-timeout 600` | 同左 | 逐字相同 |
| `acceptance` / `grader` / `analysis` | 同 confirm2 | 同 confirm2 | 逐字相同 |
| A 臂 | 原生 pi、單次 1800 秒 | 同左 | 逐字相同 |
| P 臂 argv | `vacant do pi …`；argv[0] 是 `vacant` | 同左 | argv[1:] 與 confirm2 逐字相同；argv[0] 的解析方式見本節「argv[0] 與 leakcheck」 |
| P 臂 env | 新增 `VACANT_HOME={logs}/vacant-home`；`VACANT_WORK={logs}/vacant-work` 照舊 | 同左 | 唯一新增的環境變數；兩者是姊妹目錄，不巢狀 |
| `--hooks` | 不加 | 不加 | 與 confirm2 相同；不開每步掛鉤 |
| `states` 固定句 | 結構相同；只把受測 wheel 改成 PyPI 0.9.2、機器改成 1003／2.73.0 | 結構相同；只把受測 wheel 改成 PyPI 0.9.2；引擎改成 1004 目前的 2.73.0（confirm2 當時 2.46.0，已升級） | 判定門檻、p 值、禁說邊界未改 |
| `exclusions` / `primary` / `authorization` / `stop_rules` | 同 confirm2 | 同 confirm2 | 逐字相同 |
| `known_limits` | 更新受測 wheel、機器、收據鏈落盤、argv[0] 解析、1003 parallel 歷史缺口；另寫明本批只是同題重複 | 更新受測 wheel、機器、收據鏈落盤、argv[0] 解析；另寫明本批只是同題重複 | 其餘限制照 confirm2 |
| `replication` | confirm4 兩台各自判 state；與 confirm1／1c／confirm2 只並列不併表 | 同左 | 沿用 confirm2 的 replication 原則，改成 confirm4 對象 |
| `infra_before_launch` | 冒煙擋門照 confirm2；新增 freeze 讀回要求與 1003 parallel 歷史缺口 | 同左 | 不降低 confirm2 的發射前要求 |
| `why` / `why_rerun` | 改成 PyPI wheel 與 confirm2 本機 wheel 不同 | 同左 | 問題來源不同，不是看結果後改設計 |

### argv[0] 與 leakcheck

confirm2 的 P 臂 argv[0] 是操作者本機 venv 的絕對路徑。confirm4 不能把這種路徑寫進 repo：提交前 leakcheck 會擋下新增 `/home/...`，本次交辦也明令進 git 的檔不含家目錄路徑。另一方面，`ops/redo/redo.py` 對 argv 只做 `{logs}` 等占位替換（`_subst`，`ops/redo/redo.py:999-1002`），之後直接交給 `Popen`（`ops/redo/redo.py:1081-1085`），不做 `~` 展開；所以寫 `~/dev/.../bin/vacant` 會起不來。

因此計畫採用不破壞 leakcheck 的可執行形式：argv[0] 寫 `vacant`，發射指令先把 PyPI 0.9.2 venv 的 `bin` 放到 `PATH` 最前面，使 `vacant` 在執行時解析為該 venv 的 `bin/vacant`。`build_freeze.py` 在 freeze 時 fail-closed 檢查這個解析與 `vacant --version`；解析錯或版本不是 `vacant 0.9.2` 就不產生 freeze，整批不得發射。

## 4. `VACANT_HOME` 查證

查證方法：只讀 PyPI 0.9.2 wheel 內的程式，不看任何批次結果、不呼叫模型端點；未做 L-fake，因為下列控制流在程式裡已能直接判定。模組行號是 wheel 內檔案行號。

### 4.1 `VACANT_HOME` 影響哪些路徑

- `vacant_network/intake/statepaths.py:12-22`：`VACANT_HOME` 改變 `state_dir()`；`VACANT_WORK` 有設時直接用它，否則才由 state dir 衍生 work dir。confirm4 兩者都設，且 `{logs}/vacant-home` 與 `{logs}/vacant-work` 是姊妹目錄，不巢狀。
- `vacant_network/adapters/restart.py:750-760`：restart 模式把 state dir 與 work root 排除在專案複製、掃描、快照與寫回之外。
- `vacant_network/adapters/restart.py:7463-7468`：每次重開的 run directory 放在 `work_root()` 下，也就是 confirm4 既有的 `{logs}/vacant-work`。

### 4.2 `install.json`／mode：本批不讀

- `vacant_network/adapters/mode.py:38-52` 的 `current_mode()` 會讀 `$VACANT_HOME/adapters/install.json`；`vacant_network/adapters/install.py:49-52` 也顯示 install manifest 在 `$VACANT_HOME/adapters/`。
- 但 `vacant do` 在沒有契約時走 restart 模式（`vacant_network/adapters/cli.py:124-130`）；pi 的 per-run hooks 只在 `args.hooks` 為真時接入（`cli.py:163-164`）。confirm4 不加 `--hooks`。
- 對 wheel 的 `adapters/restart.py` 搜尋 `current_mode`、`install.json`、`budget_reminder`：沒有引用。`cli.py` 中相關字串只屬於 `vacant install` 命令本身，不在 `vacant do` 的 restart 路徑。

結論：**把每格 VACANT_HOME 換成空目錄，不會因為讀不到既有 `install.json`／mode 而改變本批受測行為**。這個結論依賴「不開 `--hooks`」；開掛鉤就會變成另一種組態，與 confirm2 不可比。

### 4.3 金鑰、trust 與收據鏈：內容會變，量測政策不變

- restart 模式最後會把收據簽進專案 trace 鏈：`vacant_network/adapters/restart.py:6802-6804`；實際 append 在 `restart.py:6888-6901`。
- `Recorder` 的落盤根是 `state_dir()/trace`（`vacant_network/trace/recorder.py:116-121`、`288-295`）。第一次 append 時會呼叫 `_keys.ensure_local()` 並載入或建立 `verifier` 金鑰（`recorder.py:433-436`），genesis 記 signer（`recorder.py:516-518`）。
- 金鑰在 `$VACANT_HOME/intake/keys/<role>/`，trust 在 `$VACANT_HOME/intake/trust.json`（`vacant_network/intake/keys.py:43-66`、`108-155`）。

所以每格空 VACANT_HOME **會**產生新的本機金鑰、trust 與新鏈；收據的 signer 與鏈頭當然不同於預設 `$HOME/.vacant`。但這些狀態只在交件結果已決定、寫回與 result 產生的收尾階段使用；`restart.py:6906-6912` 也明示收據失敗 fail-open、不改結束碼。它們不餵回 agent prompt、驗收、重開次數、時限或評分。

結論：**收據鏈的身分與落盤內容會變（這正是本批要保存的東西），受測行為不變**。不應把預設 VACANT_HOME 的私鑰複製進每格歸檔；那既無必要，也會把簽章私鑰放進 run 歸檔。

### 4.4 其他狀態：auto-gc 時間戳

`vacant do` 在 restart result 寫完後會觸發非阻擋 auto-gc（`vacant_network/adapters/cli.py:199-228`；`vacant_network/adapters/hook.py:218-243`）。它讀 `$VACANT_HOME/gc_last.json` 做頻率限制；真正執行時同時掃 state dir 與 work dir（`vacant_network/retention.py:2078-2141`），其中 `compact_work` 會對超過保留數或超過 restart-work 上限的舊執行剝離 `attempt_k/w` 與 `attempt_k/snap-*`，但保留 `result.json`、收據與 `attempt_k/logs/`（`retention.py:1401-1423`）。

每格空 VACANT_HOME 沒有 `gc_last.json`，因此比共用預設 state dir 更常啟動一次背景 gc。它在結果寫完後才發生、不等完成、fail-open，不讀取也不改變 agent、驗收、重開政策或評分；**但可能改變事後歸檔中 `vacant-work` 的完整度**（舊工作區副本可能被剝離；收據、result 與 logs 保留，收據鏈本體不在回收路徑）。confirm2 的 `VACANT_WORK` 也在 `{logs}` 下，所以這不是 confirm4 新增的產品機制；差異只是 gc 頻率狀態不共用。

處置：不設 `VACANT_HOOK_NO_GC`（那會改變受測產品行為），也不複製 `gc_last.json`（它是頻率狀態，不是唯讀設定；複製或偽造時間戳反而改變產品行為）。此項列為殘餘基礎設施噪音與歸檔限制：方向無關、發生在結果決定後；量測所需的 harness 自己另存的 `workspace`、stdout、meta 與 result 不依賴 `vacant-work/attempt_k/w` 保留。

### 4.5 總結論

在本批組態（不開 `--hooks`、`VACANT_WORK` 與 `VACANT_HOME` 為姊妹目錄）下，**把 VACANT_HOME 從預設 `$HOME/.vacant` 改到每格空目錄，不改變受測的重開／驗收行為**；會改變的只是收據鏈使用每格新金鑰與新鏈、以及結果決定後 auto-gc 頻率狀態不共用（連帶影響 `vacant-work` 事後完整度，但不影響量測或收據鏈本體）。前者是保存收據鏈的目的，後者不進入政策或評分。

## 5. 模型、機器與 freeze

模型固定為 `gemma-4-12b-it-qat`；這一段**不准換模型**。兩台發射前都由交辦方讀回並提供 JSON，形狀只能是：

```json
{
  "hosts": {
    "1003": {"model": "gemma-4-12b-it-qat", "ctx": 262144, "parallel": 4, "engine": "<1003 readback>"},
    "1004": {"model": "gemma-4-12b-it-qat", "ctx": 262144, "parallel": 4, "engine": "<1004 readback>"}
  }
}
```

freeze 檢查：

- 兩台 `model` 必須正好是 `gemma-4-12b-it-qat`。
- 兩台 `ctx` 必須是 `262144`、`parallel` 必須是 `4`。
- engine 字串兩台都必須含 `2.73.0`（2026-12-01 讀回：1004 已由 confirm2 時的 2.46.0 升級；交辦方於凍結前更正）；任一不合就不產生 `freeze.json`，停下回報，不得自行換模型或改條件。
- 1004 的 parallel=4 是 confirm2 時的設定；**1003 在 confirm1 時的 parallel 沒有紀錄**。因此 parallel=4 只是 confirm4 的發射條件，不得回頭說成 confirm1 的歷史事實。

`ops/redo/audit/confirm4_20261201/build_freeze.py` 收集：兩份計畫的 redo canonical sha256（另記 raw file sha256）、`redo.py` 與本稽核包檔案 sha256、PyPI wheel sha256、`vacant --version`、PATH 解析檢查結果、venv `pip freeze --all` 的正規化清單（本機 wheel 路徑移除，wheel 本身以 sha256 表示），以及兩台讀回。私密輸入路徑只存在交辦方命令列，不寫進 `freeze.json`。

## 6. 冒煙擋門與發射指令（只供交辦方執行）

以下是**說明**，不是本次準備工作已執行的事。任一冒煙擋門或 freeze 檢查不通過就不發射。不得在看結果後加 rep、換題、改時限或換模型。

### 6.1 選定 PyPI venv 中的 `vacant`

```sh
export CONFIRM4_VENV="$HOME/dev/ops/pypi_0.9.2_venv"
export PATH="$CONFIRM4_VENV/bin:$PATH"
test "$(command -v vacant)" = "$CONFIRM4_VENV/bin/vacant"
test "$(vacant --version)" = "vacant 0.9.2"
```

第一個 `test` 是必要擋門：計畫的 argv[0] 是 `vacant`，它必須解析到 PyPI 0.9.2 venv 的 `bin/vacant`。解析錯誤時不得發射。

### 6.2 freeze

```sh
cd ~/dev/wt/devin-m2
python3 ops/redo/audit/confirm4_20261201/build_freeze.py \
  --wheel "$HOME/dev/ops/pypi_0.9.2_download/vacant_network-0.9.2-py3-none-any.whl" \
  --model-readback "$CONFIRM4_MODEL_READBACK_JSON" \
  --expected-vacant "$CONFIRM4_VENV/bin/vacant" \
  --frozen-utc "<交辦方凍結時刻>"
```

`$CONFIRM4_MODEL_READBACK_JSON` 是交辦方本機的讀回 JSON 路徑；該路徑不進 repo、不進 freeze。

### 6.3 preflight 與發射

`redo.py` 沒有逐計畫的 dry-run 子命令；發射前用 `preflight`（不呼叫模型）檢查題庫、負控制、agent 指令與計畫凍結狀態：

```sh
cd ~/dev/wt/devin-m2
python3 ops/redo/redo.py preflight --plan ops/redo/plans/confirm4_vacantdo_pypi092_pi_gemma12b_1003.json
python3 ops/redo/redo.py preflight --plan ops/redo/plans/confirm4_vacantdo_pypi092_pi_gemma12b_1004.json
```

兩台各一個 root；照 confirm2 使用 `ops/redo/redo.py run` 的方式：

```sh
python3 ops/redo/redo.py run \
  --plan ops/redo/plans/confirm4_vacantdo_pypi092_pi_gemma12b_1003.json \
  --root ~/dev/ops/redo_runs/confirm4_1003

python3 ops/redo/redo.py run \
  --plan ops/redo/plans/confirm4_vacantdo_pypi092_pi_gemma12b_1004.json \
  --root ~/dev/ops/redo_runs/confirm4_1004
```

盲性照 confirm2：全部跑完之前不評分、不看方向；infra_void 的處理只看預註冊規則。

## 7. 本次準備工作的驗證

已執行（都不是模型呼叫）：

1. `python3 -m py_compile ops/redo/audit/confirm4_20261201/build_freeze.py`：通過。
2. `build_freeze.py` 用假的、形狀正確的讀回 JSON 做端到端測試：rc 0；採到 `vacant 0.9.2`、wheel sha256 符合、兩台讀回符合、正規化 `pip freeze` 31 行；測試輸出已刪除，且掃過無絕對家目錄路徑／內網 IP。
3. `python3 ops/redo/redo.py selftest --quiet`：rc 0，`VERDICT: REDO_SELFTEST_OK（46/46）`。
4. 兩份計畫用 `redo.py preflight` 做不呼叫模型的檢查，結果都是 `VERDICT: PREFLIGHT_OK`：
   - 1003 計畫 sha256 `3e619fd10921398c1f9e148e0dd3c93c77dc373e065679dff6552fc7041db8f6`
   - 1004 計畫 sha256 `50d27b3ce0ff2cf4f0897a4b272de782a6c24838d1b5223ee16d15db38f373e8`
   - 因本次交辦禁止讀真實 `~/.pi`，此處 preflight 在暫時假 HOME 下放了一份只含兩個 provider 名稱的最小 `models.json`；它驗的是題庫、負控制、argv/provider 形狀與計畫已提交，**不是**對操作者真實 pi 設定的驗證。交辦方發射前仍要在真實環境照第 6 節重跑 preflight。
5. 以 `load_plan()` 直接載入兩份計畫：皆 `LOAD_OK`；`schema`、seed、bank、pair、A 臂、時限、acceptance、grader、analysis、tasks、reps 與 confirm2 相同，P 臂除 argv[0] 與新增 `VACANT_HOME` 外相同。
6. 掃描本稽核包與兩份計畫：無絕對家目錄路徑、無內網 IP。

未執行：正式 freeze（還沒有交辦方提供的兩台真實讀回）、正式 preflight（不得讀真實 `~/.pi`）、發射、評分、任何真模型端點呼叫。
