# Runbook：方向 C 網頁擷取 12B 重用基線（2026-11-29）

- 對應預註冊：`decisions/prereg/PREREG_20261129_C_WEB_BASELINE_12B_REUSE.md`。
- 狀態：**準備完成；本準備任務沒有發射、沒有呼叫模型端點。** 下列指令只給交辦方／發射者執行。
- 執行位置：一律從本 worktree 的 repo root 執行；指令用 `$PWD` 作為 systemd working directory。
- 私密實值（端點、教材絕對路徑）只在環境與私有 agentcfg，不進本文。

## 0. 環境與 agentcfg 的接法

先載入私有教材根並設定三個 runner 會展開的環境變數：

```bash
. "$HOME/dev/ops/d2_private.env"
export D2_PRIVATE_LIVE="$HOME/dev/ops/d2_private_live"
export D2_VENV_PYTHON="$HOME/dev/ops/d2v52_venv/bin/python"
export D2_CWEB12B_AGENTCFG_DIR="$HOME/dev/ops/agentcfg/webbase12b262k_e273"
```

agentcfg 不進 git。`run_expT.py` 的接法是：

- `load_materials_specs` 對 `materials[].dir` 做 `expandvars/expanduser`（`ops/d2/run_expT.py:147`），所以計畫內教材路徑可寫 `${D2_PRIVATE}`。
- `_setup_live_fresh` 對 `agentcfg.dir` 做同樣展開，把 `copy` 清單內的 `models.json` 複製到該格 `live/cfg/models.json`（`ops/d2/run_expT.py:745-755`）；`private_live` 與 `vacant_python` 也分別在 385、400 行展開。
- pi 執行時 `PI_CODING_AGENT_DIR` 指向該格 `live/cfg`（`ops/d2/run_expT.py:435`），命令列傳 `--provider <plan provider>` 與 `--model <plan model>`（`ops/d2/run_expT.py:541-547`）；`--provider` 過濾可比對 provider entry 的 `name` 或 `provider`（`ops/d2/run_expT.py:305-311`）。
- 因此端點只存在私有 `models.json`；計畫檔只需要 provider 名 `lms1003g12`／`lms1004g12` 與 model id `gemma-4-12b-it-qat`。

發射前核對 agentcfg 位元未變（應輸出 `e61411bbc77c82b65d9fa080188f66063147c892f823bd60cacb212fb6f6da83`；不要印出內容）：

```bash
sha256sum "$D2_CWEB12B_AGENTCFG_DIR/models.json" | cut -d' ' -f1
```

## 1. 計畫驗證（不啟動 runner）

`run_expT.py` 目前沒有 dry-run／validate CLI：CLI 只有 `run` 子命令與 `--fake/--provider/--allow-uncommitted-plan`（`ops/d2/run_expT.py:2442-2455`）。準備階段改用其 plan loader 與 provider normalizer 做唯讀驗證，**沒有呼叫 `go()`、沒有啟動 runner、沒有呼叫端點**。發射者可重跑同一檢查：

```bash
python3 - <<'PY'
import hashlib, json, os, pathlib, sys
sys.path.insert(0, os.getcwd())
import ops.d2.run_expT as R
for name in ("cweb12b_q12_1003.json", "cweb12b_q12_1004.json", "cweb12b_smoke_1003.json"):
    p = pathlib.Path("ops/d2/plans/cweb") / name
    plan = json.loads(p.read_text(encoding="utf-8"))
    assert list(plan.get("arms") or []) == ["A"]
    sets_meta, manifest_shas, _ = R.load_materials_specs(plan, include_oracle_truth=False)
    providers = R._providers_from_plan(plan, list(sets_meta))
    expected = 1 if name == "cweb12b_smoke_1003.json" else 39
    assert len(sets_meta) == expected and len(providers) == 1 and len(providers[0]["sets"]) == expected
    acfg = pathlib.Path(os.path.expandvars(os.path.expanduser(plan["agentcfg"]["dir"]))) / "models.json"
    assert hashlib.sha256(acfg.read_bytes()).hexdigest() == plan["agentcfg"]["models_json_sha256"]
    print("PLAN_OK", name, len(sets_meta), providers[0]["provider"], manifest_shas)
PY
```

預期三份都是 `PLAN_OK`；兩份正式各 39 組，冒煙 1 組。任何 assertion 失敗即停止。

## 2. 冒煙發射（只限交辦方；序號 1、set_01、r1）

```bash
systemd-run --user --unit="cweb12b-smoke-1003" --collect -q -p MemoryMax=4G --working-directory="$PWD" \
  --setenv=D2_PRIVATE="$D2_PRIVATE" \
  --setenv=D2_PRIVATE_LIVE="$D2_PRIVATE_LIVE" \
  --setenv=D2_VENV_PYTHON="$D2_VENV_PYTHON" \
  --setenv=D2_CWEB12B_AGENTCFG_DIR="$D2_CWEB12B_AGENTCFG_DIR" \
  --setenv=HOME="$HOME" --setenv=PATH="$PATH" /bin/bash -c \
  "exec python3 ops/d2/run_expT.py run --plan ops/d2/plans/cweb/cweb12b_smoke_1003.json --root $D2_PRIVATE/cweb12b_smoke_1003 --provider lms1003g12 >> $D2_PRIVATE/cweb12b_smoke_1003.log 2>&1"
```

等待結束：

```bash
while systemctl --user is-active -q "cweb12b-smoke-1003"; do sleep 30; done
tail -n 30 "$D2_PRIVATE/cweb12b_smoke_1003.log"
```

## 3. 冒煙功能擋門（只看功能，不看答對率）

```bash
export CWEB_SMOKE_ROOT="$D2_PRIVATE/cweb12b_smoke_1003"
export CWEB_MATERIALS="$D2_PRIVATE/realrev_formal_20261129/materials_formal_v2/final"
export CWEB_GATE_OUT="$D2_PRIVATE/cweb12b_smoke_gate.json"
python3 - <<'PY'
import json, os, pathlib, sys
sys.path.insert(0, os.getcwd())
from ops.redo.analysis import formal_analysis as FA

root = pathlib.Path(os.environ["CWEB_SMOKE_ROOT"])
mat = pathlib.Path(os.environ["CWEB_MATERIALS"])
cell = root / "cells" / "set_01" / "r1"
out_path = pathlib.Path(os.environ["CWEB_GATE_OUT"])

def read_json(path):
    try:
        obj = json.loads(path.read_text(encoding="utf-8"))
        return obj if isinstance(obj, dict) else {}
    except Exception:
        return {}

c0_done = read_json(cell / "c0" / "done.json")
a_cell = read_json(cell / "A" / "cell.json")
a_done = read_json(cell / "A" / "done.json")
infra_void = bool(c0_done.get("infra_void") or a_cell.get("infra_void") or a_done.get("infra_void"))

session_files = sorted((cell / "c0" / "run" / "sessions").glob("*.jsonl")) if (cell / "c0" / "run" / "sessions").is_dir() else []
assistant_messages = 0
empty_assistant_content = 0
tool_calls = 0
for path in session_files:
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            obj = json.loads(line)
        except json.JSONDecodeError:
            continue
        if not isinstance(obj, dict) or obj.get("type") != "message":
            continue
        msg = obj.get("message")
        if not isinstance(msg, dict) or msg.get("role") != "assistant":
            continue
        assistant_messages += 1
        content = msg.get("content")
        if content is None or content == "" or content == [] or content == {}:
            empty_assistant_content += 1
        if isinstance(content, list):
            tool_calls += sum(1 for item in content if isinstance(item, dict) and item.get("type") == "toolCall")
        elif isinstance(content, dict) and content.get("type") == "toolCall":
            tool_calls += 1

report_path = cell / "c0" / "report.md"
template_path = mat / "sets" / "set_01" / "template.md"
report_bytes = report_path.read_bytes() if report_path.is_file() else b""
template_bytes = template_path.read_bytes() if template_path.is_file() else b""
report_written = bool(report_bytes) and report_bytes != template_bytes

sets, claims_by_set, _ = FA.load_manifest(mat / "manifest.json")
filled_lines = 0
scorer_parse_ok = False
if report_bytes and "set_01" in claims_by_set:
    try:
        scored = FA.score_report_text(report_bytes.decode("utf-8", "replace"), claims_by_set["set_01"], "v2.1")
        filled_lines = int(scored.get("filled_lines") or 0)
        scorer_parse_ok = True
    except Exception:
        scorer_parse_ok = False

checks = {
    "model_issued_tool_call": tool_calls > 0,
    "report_md_written": report_written,
    "scorer_parse_at_least_one_filled_line": scorer_parse_ok and filled_lines >= 1,
    "no_empty_assistant_content": assistant_messages > 0 and empty_assistant_content == 0,
    "no_infra_void": not infra_void,
}
result = {
    "schema": "vacant.cweb12b.smoke_gate/1",
    "pass": all(checks.values()),
    "checks": checks,
    "counts": {
        "session_jsonl_files": len(session_files),
        "assistant_messages": assistant_messages,
        "empty_assistant_content": empty_assistant_content,
        "tool_calls": tool_calls,
        "filled_lines": filled_lines,
    },
}
out_path.write_text(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
print(json.dumps(result, ensure_ascii=False, sort_keys=True))
sys.exit(0 if result["pass"] else 1)
PY
```

結束碼必須是 0，且輸出 `"pass":true`。任一項失敗：**不得發射正式兩個 root**。此檢查不輸出答案值、不輸出 verdict、不看答對率；冒煙 root 永不進分析。

## 4. 正式發射（冒煙通過後；兩台可同時）

1003（39 組 × r1/r2）：

```bash
systemd-run --user --unit="cweb12b-q12-1003" --collect -q -p MemoryMax=4G --working-directory="$PWD" \
  --setenv=D2_PRIVATE="$D2_PRIVATE" \
  --setenv=D2_PRIVATE_LIVE="$D2_PRIVATE_LIVE" \
  --setenv=D2_VENV_PYTHON="$D2_VENV_PYTHON" \
  --setenv=D2_CWEB12B_AGENTCFG_DIR="$D2_CWEB12B_AGENTCFG_DIR" \
  --setenv=HOME="$HOME" --setenv=PATH="$PATH" /bin/bash -c \
  "exec python3 ops/d2/run_expT.py run --plan ops/d2/plans/cweb/cweb12b_q12_1003.json --root $D2_PRIVATE/cweb12b_q12_1003 --provider lms1003g12 >> $D2_PRIVATE/cweb12b_q12_1003.log 2>&1"
```

1004（39 組 × r1/r2）：

```bash
systemd-run --user --unit="cweb12b-q12-1004" --collect -q -p MemoryMax=4G --working-directory="$PWD" \
  --setenv=D2_PRIVATE="$D2_PRIVATE" \
  --setenv=D2_PRIVATE_LIVE="$D2_PRIVATE_LIVE" \
  --setenv=D2_VENV_PYTHON="$D2_VENV_PYTHON" \
  --setenv=D2_CWEB12B_AGENTCFG_DIR="$D2_CWEB12B_AGENTCFG_DIR" \
  --setenv=HOME="$HOME" --setenv=PATH="$PATH" /bin/bash -c \
  "exec python3 ops/d2/run_expT.py run --plan ops/d2/plans/cweb/cweb12b_q12_1004.json --root $D2_PRIVATE/cweb12b_q12_1004 --provider lms1004g12 >> $D2_PRIVATE/cweb12b_q12_1004.log 2>&1"
```

等待兩台結束：

```bash
while systemctl --user is-active -q "cweb12b-q12-1003" || systemctl --user is-active -q "cweb12b-q12-1004"; do sleep 60; done
tail -n 5 "$D2_PRIVATE/cweb12b_q12_1003.log"
tail -n 5 "$D2_PRIVATE/cweb12b_q12_1004.log"
```

完整性只看存在性與 infra 計數，不看 report 或 verdict；兩邊都應是 78 個 rep cell（39 組 × 2）且無 uncaught `ERROR`：

```bash
python3 - <<'PY'
import json, os, pathlib
priv = pathlib.Path(os.environ["D2_PRIVATE"])
for host in ("1003", "1004"):
    root = priv / f"cweb12b_q12_{host}"
    reps = sorted((root / "cells").glob("*/r*")) if (root / "cells").is_dir() else []
    infra = 0
    missing = 0
    for rep in reps:
        try:
            c0 = json.loads((rep / "c0" / "done.json").read_text())
            ac = json.loads((rep / "A" / "cell.json").read_text())
            ad = json.loads((rep / "A" / "done.json").read_text())
            infra += int(bool(c0.get("infra_void") or ac.get("infra_void") or ad.get("infra_void")))
        except Exception:
            missing += 1
    log = (root / "runner.log").read_text(errors="replace") if (root / "runner.log").is_file() else ""
    print(host, "rep_cells", len(reps), "missing_required_json", missing, "infra_void", infra, "runner_ERROR", "ERROR" in log)
PY
```

## 5. 分析前檢查

核對分析依賴位元；兩個 `test` 都必須無聲通過：

```bash
test "$(sha256sum ops/redo/analysis/formal_analysis.py | cut -d' ' -f1)" = "a50aedce4d700cdf62e0ca8f943137affd1897240fb0a075cae35ef67f1c4dd3"
test "$(sha256sum ops/redo/analysis/routing_baseline_analysis.py | cut -d' ' -f1)" = "a63fda8ee6a9c65d3e294aeaa8c9e5b786af79ecb237e948f5b631359a1b2d48"
```

建立 #114 要求的 root 形狀（只建 symlink 檢視；不複製、不改原 root）。若 `$D2_PRIVATE/cweb_analysis_views` 已存在，停止並人工確認，不準覆蓋：

```bash
export CWEB_VIEWS="$D2_PRIVATE/cweb_analysis_views"
test ! -e "$CWEB_VIEWS" || { echo "analysis views already exist; stop"; exit 1; }
mkdir -p "$CWEB_VIEWS"
for host in 1003 1004; do
  mkdir -p "$CWEB_VIEWS/routebase_m09_${host}/cells"
  for w in 01 02 03 04 05 06 07 08; do
    for d in "$D2_PRIVATE/repairformal_w${w}_q9_${host}"/cells/set_*; do
      ln -s "$d" "$CWEB_VIEWS/routebase_m09_${host}/cells/$(basename "$d")"
    done
  done
  ln -s "$D2_PRIVATE/cweb12b_q12_${host}" "$CWEB_VIEWS/routebase_m12_${host}"
done
```

## 6. 12B 對 9B 主比較（12B 全批完成後；27B 尚未補跑也可用）

這段只呼叫已凍結的 #114／formal_analysis 函式；不改分析程式、不輸出答案值。缺少 m27 是預期情況，與 m09/m12 自身缺格分開報告：

```bash
python3 - <<'PY'
import json, os, pathlib, sys
sys.path.insert(0, os.getcwd())
from ops.redo.analysis import routing_baseline_analysis as RA
from ops.redo.analysis import formal_analysis as FA

priv = pathlib.Path(os.environ["D2_PRIVATE"])
views = priv / "cweb_analysis_views"
manifest = priv / "realrev_formal_20261129/materials_formal_v2/final/manifest.json"
sets, claims_by_set, _ = FA.load_manifest(manifest)
roots = [views / f"routebase_{tag}_{host}" for host in RA.HOSTS for tag in ("m09", "m12")]
scanned = RA.scan_roots(roots, sets, claims_by_set)
counts = dict(scanned.get("error_counts", {}))
expected_m27_missing = len(sets) * len(RA.REPS)
m27_missing = int(counts.get("missing_assigned_cell", 0))
structural_errors = {k: v for k, v in counts.items() if k != "missing_assigned_cell"}

cells = scanned["cells"]
groups, excluded = RA.valid_groups(cells, sets, ("m09", "m12"))
rows = RA.pair_rows(cells, groups, "m09", "m12", scanned["group_host"])
diffs = [r["x_large"] - r["x_small"] for r in rows]
dtwo = [r["x_two_stage"] - r["x_large"] for r in rows]
d = 2 * len(rows)

def ratio(num, den):
    return RA.ratio(num, den)

stats = None
if rows:
    stats = {
        "large_minus_small_per_group": {
            "mean": FA.mean(diffs),
            "ci95": FA.bootstrap_mean_ci(diffs),
            "permutation": FA.sign_flip_pvalue(diffs),
        },
        "two_stage_descriptive_no_wall": {
            "escalation_rate_e": ratio(sum(r["escalated"] for r in rows), d),
            "p_large_full_given_small_fdet": ratio(sum(r["cond_large_full"] for r in rows), sum(r["cond_n"] for r in rows)),
            "false_pass_over_all_drafts": ratio(sum(r["false_pass"] for r in rows), d),
            "false_pass_over_untriggered_drafts": ratio(sum(r["false_pass"] for r in rows), sum(r["untriggered"] for r in rows)),
            "expected_full_correct_two_stage": ratio(sum(r["x_two_stage"] for r in rows), d),
            "expected_full_correct_direct_large": ratio(sum(r["x_large"] for r in rows), d),
            "expected_full_correct_small": ratio(sum(r["x_small"] for r in rows), d),
            "two_stage_minus_large_per_group": {"mean": FA.mean(dtwo), "ci95": FA.bootstrap_mean_ci(dtwo)},
            "note": "m09->m12 two-stage is descriptive in this reuse prereg; wall ratio requires S and is not estimated here",
        },
    }

result = {
    "schema": "vacant.cweb12b.m09_m12_analysis/1",
    "groups_planned": len(sets),
    "valid_groups_m09_m12": len(groups),
    "excluded_groups": {"count": len(excluded), "reasons": dict(sorted(excluded.items()))},
    "missing_assigned_cell_errors": m27_missing,
    "expected_missing_assigned_cell_errors_when_m27_absent": len(sets) * len(RA.REPS),
    "structural_harness_error_counts": structural_errors,
    "per_model": {tag: RA.model_summary(cells, tag, groups) for tag in ("m09", "m12")} if groups else {},
    "m12_minus_m09": stats,
}
out = priv / "cweb12b_m09m12_analysis.json"
out.write_text(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
if stats:
    mm = stats["large_minus_small_per_group"]
    print(f"在重用正式批、9B 結果已知的前提下，12B 對 9B 的每組整份全對差為 {mm['mean']:+.3f}／組（95% 區間 [{mm['ci95']['lower']:+.3f}, {mm['ci95']['upper']:+.3f}]，置換 p={mm['permutation']['p']:.4f}；有效組 {len(groups)}/{len(sets)}）。")
else:
    print("無有效組；無法計算主比較。")
bad = bool(structural_errors) or m27_missing != expected_m27_missing or not rows
sys.exit(2 if bad else 0)
PY
```

結束碼 2 表示 harness 形狀錯或缺格數不符合預期，不得人工改判。有效組排除超過 10% 時，結論必須附分子分母（輸出 JSON 已有 `excluded_groups`）。

## 7. 27B 補跑後的完整 #114 分析

27B 的 Colab 計畫尚未存在，本 runbook 不捏造其 root。27B root 產生後，在同一個 `$CWEB_VIEWS` 下把它們連成 `routebase_m27_1003` 與 `routebase_m27_1004`（同組 host 標籤沿用序號 parity），並準備符合 #114 定義的 `switch_timing.json`。然後執行：

```bash
python3 ops/redo/analysis/routing_baseline_analysis.py \
  --manifest "$D2_PRIVATE/realrev_formal_20261129/materials_formal_v2/final/manifest.json" \
  --roots "$CWEB_VIEWS/routebase_m09_1003" "$CWEB_VIEWS/routebase_m09_1004" \
          "$CWEB_VIEWS/routebase_m12_1003" "$CWEB_VIEWS/routebase_m12_1004" \
          "$CWEB_VIEWS/routebase_m27_1003" "$CWEB_VIEWS/routebase_m27_1004" \
  --switch-timing "$D2_PRIVATE/cweb_switch_timing.json" \
  --out "$D2_PRIVATE/cweb_routing_baseline_analysis.json"
```

- 若 27B 上下文不到 262,144：這份輸出中所有涉及 m27 的數字只描述，不作確認性三選一判讀。
- 若沒有符合定義的 S，不要提供 `--switch-timing`；程式會依預註冊判「未定」，不得補 0。
- 結束碼 2＝harness 錯誤，判「作廢（harness 錯誤）」，不得人工改判。

## 8. 明確禁止

1. 不得用冒煙 root 做任何品質分析。
2. 不得在 12B 全批完成前彙總 12B verdict／整份全對。
3. 不得修改 9B 正式批 root、教材、凍結頁或分析程式來配合 root 形狀。
4. 不得把缺失的換模型時間 S 補 0；不得把 27B 低上下文結果說成同上下文確認證據。
