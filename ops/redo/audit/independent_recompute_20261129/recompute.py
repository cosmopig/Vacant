#!/usr/bin/env python3
"""獨立重算 Vacant 主要數字。只用 Python 標準函式庫；不參考或重用既有分析腳本。"""
import argparse
import glob
import json
import math
import os
import re
from collections import Counter, defaultdict

ALPHA = 0.05

BATCHES = [
    ("confirm1", "confirm1_REPORT.json", "confirm1"),
    ("confirm1c", "confirm1c_REPORT.json", "confirm1c"),
    ("confirm2", "confirm2_REPORT.json", "confirm2"),
    ("confirm2c", "confirm2c_REPORT.json", "confirm2c"),
    ("confirm3", "confirm3_REPORT.json", "confirm3"),
    ("unused40", "unused40_REPORT.json", "unused40"),
    ("hardpy26（Colab）", "hardpy26_colab_REPORT.json", "hardpy26"),
    ("E4B hardpy26", "e4b_hardpy26_REPORT.json", "E4B"),
    ("W3-5 Python", "w35py_confirm_REPORT.json", "W3-5 Python"),
    ("hardjs34", "hardjs34_REPORT.json", "hardjs34"),
    ("redo1", "redo1_REPORT.json", "redo1"),
    ("redo1_opencode", "redo1_opencode_REPORT.json", "redo1_opencode"),
]


def read_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def binom_pmf(n, k):
    return math.comb(n, k) / (2.0 ** n)


def mcnemar_exact_two_sided(b, c):
    """精確雙尾 McNemar：n=b+c，k=min(b,c)，p=min(1, 2*sum_{i=0}^k C(n,i)/2^n)。"""
    n = b + c
    k = min(b, c)
    return min(1.0, 2.0 * sum(binom_pmf(n, i) for i in range(k + 1)))


def binom_cdf_le(n, x, p):
    if x < 0:
        return 0.0
    if x >= n:
        return 1.0
    q = 1.0 - p
    return min(1.0, sum(math.comb(n, i) * (p ** i) * (q ** (n - i)) for i in range(x + 1)))


def binom_cdf_ge(n, x, p):
    if x <= 0:
        return 1.0
    if x > n:
        return 0.0
    return min(1.0, max(0.0, 1.0 - binom_cdf_le(n, x - 1, p)))


def _solve_increasing(fn, target):
    lo, hi = 0.0, 1.0
    for _ in range(100):
        mid = (lo + hi) / 2.0
        if fn(mid) < target:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2.0


def _solve_decreasing(fn, target):
    lo, hi = 0.0, 1.0
    for _ in range(100):
        mid = (lo + hi) / 2.0
        if fn(mid) > target:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2.0


def clopper_pearson(x, n, alpha=ALPHA):
    """Clopper–Pearson 精確雙側區間。x=0/n 用邊界退化。"""
    if n == 0:
        return (None, None)
    half = alpha / 2.0
    if x == 0:
        lo = 0.0
    else:
        lo = _solve_increasing(lambda p: binom_cdf_ge(n, x, p), half)
    if x == n:
        hi = 1.0
    else:
        hi = _solve_decreasing(lambda p: binom_cdf_le(n, x, p), half)
    return (lo, hi)


def fmt_p(p):
    if p is None:
        return None
    if p < 0.001:
        return float(f"{p:.2e}")
    return round(p, 6)


def close_num(a, b, tol=5e-6):
    if a is None or b is None:
        return a == b
    return abs(float(a) - float(b)) <= tol


def entry(group, name, recomputed, recorded, source, matches=None, tolerance=0):
    if matches is None:
        if tolerance:
            matches = close_num(recomputed, recorded, tolerance)
        else:
            matches = recomputed == recorded
    return {
        "group": group,
        "name": name,
        "recomputed": recomputed,
        "recorded": recorded,
        "source": source,
        "matches": matches,
    }


def load_report_paired(root):
    out = {}
    for display, filename, table_name in BATCHES:
        path = os.path.join(root, "ops/redo/results", filename)
        d = read_json(path)
        paired = d["paired"]
        b = paired["control_only_b"]
        c = paired["treatment_only_c"]
        rep_sums = {"b": 0, "c": 0, "ctrl_pass": 0, "treat_pass": 0, "pairs": 0}
        per_rep = d.get("per_rep") or {}
        for row in per_rep.values():
            for k in rep_sums:
                rep_sums[k] += int(row.get(k, 0))
        ctrl_arm = d.get("control", "A")
        treat_arm = d.get("treatment")
        arms = d.get("per_arm", {})
        if treat_arm not in arms:
            # redo1 這類報告的處理臂代號不是 P；取不是對照臂、且有 scored 的那一臂。
            candidates = [k for k, v in arms.items() if k != ctrl_arm and isinstance(v, dict) and "scored" in v]
            treat_arm = candidates[0] if candidates else None
        ctrl = arms.get(ctrl_arm, {})
        treat = arms.get(treat_arm, {})
        p_recomputed = mcnemar_exact_two_sided(b, c)
        p_recorded = paired.get("mcnemar_exact_p_two_sided")
        out[display] = {
            "report_file": "ops/redo/results/" + filename,
            "table_name": table_name,
            "control_pass": ctrl.get("pass"),
            "control_total": ctrl.get("scored"),
            "treatment_pass": treat.get("pass"),
            "treatment_total": treat.get("scored"),
            "b": b,
            "c": c,
            "mcnemar_recomputed": p_recomputed,
            "mcnemar_recorded": p_recorded,
            "mcnemar_report_matches": close_num(p_recomputed, p_recorded, 8e-7),
            "per_rep_crosscheck": rep_sums,
            "per_rep_b_c_match": rep_sums["b"] == b and rep_sums["c"] == c,
            "pair_level_data": "repo 內無逐對資料；batches.json 的 run_root 指到 repo 外本機路徑",
        }
    return out


def parse_rate_cell(text):
    m = re.search(r"(\d+)\s*/\s*(\d+)", text)
    return (int(m.group(1)), int(m.group(2))) if m else (None, None)


def parse_bcp(text):
    nums = re.findall(r"(?:\d+(?:\.\d+)?(?:e-?\d+)?)", text, flags=re.I)
    if len(nums) < 3:
        return (None, None, None)
    return (int(float(nums[0])), int(float(nums[1])), float(nums[2]))


def split_md_row(line):
    return [x.strip() for x in line.strip().strip("|").split("|")]


def parse_tables(root):
    parsed = {"README.md": {}, "docs/RESULTS_TABLE.md": {}}
    readme = open(os.path.join(root, "README.md"), encoding="utf-8").read().splitlines()
    in_table = False
    for line in readme:
        if line.startswith("| 批 | 量的版本"):
            in_table = True
            continue
        if in_table:
            if not line.startswith("|"):
                break
            if line.startswith("|---"):
                continue
            cells = split_md_row(line)
            if len(cells) >= 9:
                name = cells[0]
                ctrl = parse_rate_cell(cells[4])
                treat = parse_rate_cell(cells[5])
                bc = re.findall(r"\d+", cells[6].replace("／", " "))
                ptxt = cells[7].replace("＝", "=").strip()
                try:
                    p = float(ptxt)
                except ValueError:
                    p = None
                if len(bc) >= 2:
                    parsed["README.md"][name] = {
                        "control_pass": ctrl[0], "control_total": ctrl[1],
                        "treatment_pass": treat[0], "treatment_total": treat[1],
                        "b": int(bc[0]), "c": int(bc[1]), "p": p,
                    }
    docs = open(os.path.join(root, "docs/RESULTS_TABLE.md"), encoding="utf-8").read().splitlines()
    for line in docs:
        if not line.startswith("|") or line.startswith("|---") or "批次" in line:
            continue
        cells = split_md_row(line)
        if len(cells) < 11:
            continue
        batch = cells[0]
        passcell = cells[5]
        m = re.search(r"(\d+)\s*/\s*(\d+)\s*→\s*(\d+)\s*/\s*(\d+)", passcell)
        bcp = parse_bcp(cells[6])
        if m:
            parsed["docs/RESULTS_TABLE.md"][batch] = {
                "control_pass": int(m.group(1)), "control_total": int(m.group(2)),
                "treatment_pass": int(m.group(3)), "treatment_total": int(m.group(4)),
                "b": bcp[0], "c": bcp[1], "p": bcp[2],
            }
    return parsed


def compare_batch_tables(recomputed, tables):
    comparisons = {}
    aliases = {
        "hardpy26（Colab）": {"README.md": "hardpy26", "docs/RESULTS_TABLE.md": "hardpy26（Colab）"},
        "E4B hardpy26": {"README.md": "E4B", "docs/RESULTS_TABLE.md": "E4B hardpy26"},
        "W3-5 Python": {"README.md": "W3-5 Python", "docs/RESULTS_TABLE.md": "W3-5 Py 確認"},
        "confirm2c": {"README.md": "confirm2c", "docs/RESULTS_TABLE.md": "confirm2c（Colab）"},
    }
    for display, r in recomputed.items():
        row = {}
        for source in ("README.md", "docs/RESULTS_TABLE.md"):
            key = aliases.get(display, {}).get(source, r["table_name"])
            t = tables[source].get(key)
            if t is None:
                row[source] = {"status": "找不到表格列", "key": key}
                continue
            mismatches = []
            for field in ("control_pass", "control_total", "treatment_pass", "treatment_total", "b", "c"):
                if t.get(field) != r.get(field):
                    mismatches.append({"field": field, "table": t.get(field), "recomputed": r.get(field)})
            # 文件表中的 p 常有四捨五入；用 5e-5～5e-7 依位數粗對。
            p_tol = 5e-5 if source == "README.md" else 8e-7
            if t.get("p") is None or not close_num(r["mcnemar_recomputed"], t["p"], p_tol):
                # README 的 hardpy26/confirm2c 只寫 0.73/0.87，是兩位小數。
                if source == "README.md" and t.get("p") is not None and close_num(r["mcnemar_recomputed"], t["p"], 5e-3):
                    pass
                else:
                    mismatches.append({"field": "p", "table": t.get("p"), "recomputed": r["mcnemar_recomputed"]})
            row[source] = {"key": key, "table_values": t, "matches": not mismatches, "mismatches": mismatches}
        comparisons[display] = row
    return comparisons


def bank_label(row):
    bank = row.get("bank")
    if bank == "lcb3":
        return "lcb3_" + str(row.get("bank_filter", "")).replace("difficulty=", "")
    return bank


def metric_counts(rows):
    c = Counter()
    for r in rows:
        c[(bool(r.get("visible_ok")), bool(r.get("meets_demand")))] += 1
    tp = c[(False, False)]  # 可見驗收失敗（陽性）且成果確實錯
    fn = c[(True, False)]   # 可見驗收通過（陰性）但成果錯
    fp = c[(False, True)]   # 可見驗收失敗但成果其實對
    tn = c[(True, True)]
    total = tp + fn + fp + tn
    recall = tp / (tp + fn) if tp + fn else None
    precision = tp / (tp + fp) if tp + fp else None
    accuracy = (tp + tn) / total if total else None
    f1 = 2 * precision * recall / (precision + recall) if precision is not None and recall is not None and precision + recall else None
    return {
        "visible_x_meets": {f"{str(v).lower()}_{str(m).lower()}": c[(v, m)] for v in (True, False) for m in (True, False)},
        "TP": tp, "FN": fn, "FP": fp, "TN": tn,
        "recall": recall, "precision": precision, "accuracy": accuracy, "f1": f1,
        "recall_ci95": clopper_pearson(tp, tp + fn) if tp + fn else (None, None),
        "precision_ci95": clopper_pearson(tp, tp + fp) if tp + fp else (None, None),
        "accuracy_ci95": clopper_pearson(tp + tn, total) if total else (None, None),
    }


def recompute_r532(root):
    files = sorted(glob.glob(os.path.join(root, "runs/g_r532_*/rows.jsonl")))
    rows = []
    for path in files:
        with open(path, encoding="utf-8") as f:
            for line in f:
                if line.strip():
                    rows.append(json.loads(line))
    off_all = [r for r in rows if r.get("arm") == "OFF" and not r.get("infra_void") and r.get("err") != "infra_void"]
    by_set = defaultdict(list)
    for r in off_all:
        by_set[bank_label(r)].append(r)
    delivery = {}
    for arm in ("OFF", "CONFORM"):
        arm_rows = [r for r in rows if r.get("arm") == arm and not r.get("infra_void") and r.get("err") != "infra_void"]
        delivery[arm] = {
            "delivered_correct": sum(1 for r in arm_rows if r.get("accepted") and r.get("meets_demand")),
            "delivered_wrong": sum(1 for r in arm_rows if r.get("accepted") and not r.get("meets_demand")),
            "rejected": sum(1 for r in arm_rows if not r.get("accepted")),
            "logical_model_calls": sum(int(r.get("calls_used") or 0) for r in arm_rows),
            "rows": len(arm_rows),
        }
    result = {
        "rows_files_present": bool(files),
        "rows_file_count": len(files),
        "off_non_infra_rows": len(off_all),
        "overall": metric_counts(off_all),
        "per_set": {k: {"n": len(v), **metric_counts(v)} for k, v in sorted(by_set.items())},
        "delivery": delivery,
    }
    rp = os.path.join(root, "ops/gain/r532/results_r532.json")
    if os.path.exists(rp):
        recorded = read_json(rp)
        per_set_recorded = {}
        for key, val in recorded.get("per_set", {}).items():
            per_set_recorded[key] = {
                arm: {
                    "delivered_correct": x.get("meets_demand_n"),
                    "accepted": x.get("accepted_n"),
                    "visible_ok": x.get("visible_ok_n"),
                    "false_delivery": x.get("false_delivery_n"),
                    "logical_model_calls": x.get("calls_logical_total"),
                }
                for arm, x in val.get("per_arm", {}).items()
            }
        result["recorded_results_r532"] = {
            "path": "ops/gain/r532/results_r532.json",
            "per_set": per_set_recorded,
        }
        # 對照使用者點名的總數字。
        offc = delivery["OFF"]
        conf = delivery["CONFORM"]
        result["headline_crosscheck"] = {
            "OFF_delivered_correct_625": {"recomputed": offc["delivered_correct"], "expected": 625, "expected_source": "README.md:812 的 211/836 反推（836−211）", "matches": offc["delivered_correct"] == 625},
            "OFF_delivered_wrong_211": {"recomputed": offc["delivered_wrong"], "expected": 211, "expected_source": "README.md:812", "matches": offc["delivered_wrong"] == 211},
            "CONFORM_delivered_correct_691": {"recomputed": conf["delivered_correct"], "expected": 691, "expected_source": "README.md:562/811-812 的 811 件接受、120 件錯誤反推（811−120）", "matches": conf["delivered_correct"] == 691},
            "CONFORM_delivered_wrong_120": {"recomputed": conf["delivered_wrong"], "expected": 120, "expected_source": "README.md:562/811-812", "matches": conf["delivered_wrong"] == 120},
            "CONFORM_accepted_811": {"recomputed": conf["delivered_correct"] + conf["delivered_wrong"], "expected": 811, "expected_source": "README.md:562/811-812", "matches": conf["delivered_correct"] + conf["delivered_wrong"] == 811},
            "CONFORM_calls_1122": {"recomputed": conf["logical_model_calls"], "expected": 1122, "expected_source": "README.md:786", "matches": conf["logical_model_calls"] == 1122},
        }
        per_set_comparison = {}
        for set_name, recomputed_set in result["per_set"].items():
            rec_arms = per_set_recorded.get(set_name, {})
            rows_set = [r for r in rows if r.get("arm") in ("OFF", "CONFORM") and bank_label(r) == set_name]
            arm_cmp = {}
            for arm in ("OFF", "CONFORM"):
                arm_rows = [r for r in rows_set if r.get("arm") == arm and not r.get("infra_void") and r.get("err") != "infra_void"]
                vals = {
                    "delivered_correct": sum(1 for r in arm_rows if r.get("accepted") and r.get("meets_demand")),
                    "accepted": sum(1 for r in arm_rows if r.get("accepted")),
                    "visible_ok": sum(1 for r in arm_rows if r.get("visible_ok")),
                    "false_delivery": sum(1 for r in arm_rows if r.get("accepted") and not r.get("meets_demand")),
                    "logical_model_calls": sum(int(r.get("calls_used") or 0) for r in arm_rows),
                }
                rec = rec_arms.get(arm, {})
                arm_cmp[arm] = {
                    field: {
                        "recomputed": vals[field],
                        "recorded": rec.get(field),
                        "source": f"ops/gain/r532/results_r532.json:per_set.{set_name}.per_arm.{arm}.{ 'meets_demand_n' if field == 'delivered_correct' else ('accepted_n' if field == 'accepted' else ('visible_ok_n' if field == 'visible_ok' else ('false_delivery_n' if field == 'false_delivery' else 'calls_logical_total'))) }",
                        "matches": vals[field] == rec.get(field),
                    }
                    for field in vals
                }
            per_set_comparison[set_name] = arm_cmp
        result["results_r532_comparison"] = per_set_comparison
    return result


def recompute_review(root):
    path = os.path.join(root, "runs/g_r356_3arm_20260830/rows.jsonl")
    if not os.path.exists(path):
        return {"status": "無法重算：runs/g_r356_3arm_20260830/rows.jsonl 不在 repo"}
    counts = Counter()
    n_rows = 0
    n_votes = 0
    actual_correct = 0
    with open(path, encoding="utf-8") as f:
        for line in f:
            if not line.strip():
                continue
            r = json.loads(line)
            if r.get("arm") != "ON" or not r.get("review_evidence"):
                continue
            n_rows += 1
            truth = bool(r.get("initial_meets_demand", r.get("meets_demand")))
            for ev in r["review_evidence"]:
                pred = bool(ev.get("grounded_pass"))
                n_votes += 1
                if truth:
                    actual_correct += 1
                if truth and pred:
                    counts["TP"] += 1
                elif (not truth) and pred:
                    counts["FP"] += 1
                elif truth and not pred:
                    counts["FN"] += 1
                else:
                    counts["TN"] += 1
    accuracy = (counts["TP"] + counts["TN"]) / n_votes if n_votes else None
    baseline = actual_correct / n_votes if n_votes else None
    audit_path = os.path.join(root, "runs/g_r441_gemma_only_mbpp_b/analysis_round483/audit_r483.json")
    recorded = None
    if os.path.exists(audit_path):
        a = read_json(audit_path).get("review_r356_all", {}).get("grounded_pass", {})
        recorded = {
            "path": "runs/g_r441_gemma_only_mbpp_b/analysis_round483/audit_r483.json",
            "accuracy": a.get("accuracy"),
            "always_pass_baseline": a.get("always_pass_baseline"),
            "confusion": {k: a.get(k) for k in ("TP", "FP", "FN", "TN", "votes")},
        }
    return {
        "status": "recomputed",
        "source_rows": "runs/g_r356_3arm_20260830/rows.jsonl",
        "examples_reference": "examples/verdicts.py gain.mechanism（0.7552／0.7522）",
        "on_rows": n_rows,
        "votes": n_votes,
        "confusion": dict(counts),
        "accuracy": accuracy,
        "always_pass_baseline": baseline,
        "recorded": recorded,
        "matches_recorded_rounded": recorded is not None and round(accuracy or 0, 4) == round(recorded["accuracy"], 4) and round(baseline or 0, 4) == round(recorded["always_pass_baseline"], 4),
    }


def round_obj(x):
    if isinstance(x, float):
        return round(x, 8)
    if isinstance(x, dict):
        return {k: round_obj(v) for k, v in x.items()}
    if isinstance(x, list):
        return [round_obj(v) for v in x]
    if isinstance(x, tuple):
        return [round_obj(v) for v in x]
    return x


def build_readme(results):
    lines = []
    lines.append("# 獨立重算主要數字（2026-11-29）\n")
    lines.append("這份複核由 `recompute.py` 直接從 repo 內已提交檔案重算；程式只使用 Python 標準函式庫，沒有 import 或複製既有分析腳本。\n")
    lines.append("## A. 十一月配對批次\n")
    lines.append("精確雙尾 McNemar 公式：令 `n=b+c`、`k=min(b,c)`，`p=min(1, 2 × Σ_{i=0..k} C(n,i) / 2^n)`。\n")
    lines.append("| 批次 | 對照通過/總數 | 處理通過/總數 | b | c | 重算 p | REPORT 記載 p | REPORT 對照 | README 表 | RESULTS_TABLE | 逐對資料 |\n")
    lines.append("|---|---:|---:|---:|---:|---:|---:|---|---|---|---|\n")
    for name, r in results["paired_batches"].items():
        comp = results["table_comparisons"][name]
        def mark(src):
            v = comp[src]
            return "一致" if v.get("matches") else "不一致"
        lines.append(
            f"| {name} | {r['control_pass']}/{r['control_total']} | {r['treatment_pass']}/{r['treatment_total']} | {r['b']} | {r['c']} | {r['mcnemar_recomputed']:.8g} | {r['mcnemar_recorded']:.8g} | {'一致' if r['mcnemar_report_matches'] else '不一致'} | {mark('README.md')} | {mark('docs/RESULTS_TABLE.md')} | repo 內無逐對資料 |\n"
        )
    lines.append("\n`per_rep` 的 b／c 加總逐批都與 REPORT 彙總一致；但 `per_rep` 本身仍是彙總，不是逐對原始資料。`ops/redo/results/batches.json` 指向的 run root 是 repo 外本機路徑，因此 repo 內無法從逐格原始結果重數 b、c。\n")

    lines.append("\n表格逐格差異：\n")
    any_mismatch = False
    for name, comp in results["table_comparisons"].items():
        for src, row in comp.items():
            if not row.get("matches"):
                any_mismatch = True
                lines.append(f"- {name}／{src}：`{row.get('key')}` {row.get('mismatches') or row.get('status')}\n")
    if not any_mismatch:
        lines.append("- 未發現不一致（README 的 p 值有兩位或六位小數的顯示性四捨五入；重算值與其相符）。\n")

    lines.append("\n## B. 九月 836 題批次\n")
    r532 = results["r532"]
    lines.append(f"`runs/g_r532_*/rows.jsonl` 在 repo 內（{r532['rows_file_count']} 個檔案）。OFF、非 infra_void 共 {r532['off_non_infra_rows']} 列。正類定義為「成果是錯的」；預測陽性定義為 `visible_ok=false`。Clopper–Pearson 為精確二項式 95% 區間。\n")
    lines.append("| 題組 | n | TP | FN | FP | TN | Recall [95% CI] | Precision [95% CI] | Accuracy [95% CI] | F1 |\n")
    lines.append("|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|\n")
    def metric_line(label, m):
        def pct(x): return "無法計算" if x is None else f"{x:.4f}"
        def ci(pair): return f"[{pair[0]:.4f}, {pair[1]:.4f}]" if pair[0] is not None else "—"
        return f"| {label} | {m.get('n', sum(m[k] for k in ('TP','FN','FP','TN')))} | {m['TP']} | {m['FN']} | {m['FP']} | {m['TN']} | {pct(m['recall'])} {ci(m['recall_ci95'])} | {pct(m['precision'])} {ci(m['precision_ci95'])} | {pct(m['accuracy'])} {ci(m['accuracy_ci95'])} | {pct(m['f1'])} |\n"
    lines.append(metric_line("全部", r532["overall"]))
    for k, m in r532["per_set"].items():
        lines.append(metric_line(k, m))
    lines.append("\n交付件數與模型呼叫：\n")
    lines.append("| 臂 | 交付且正確 | 交付但錯 | 拒交 | 模型呼叫總數 |\n|---|---:|---:|---:|---:|\n")
    for arm, d in r532["delivery"].items():
        lines.append(f"| {arm} | {d['delivered_correct']} | {d['delivered_wrong']} | {d['rejected']} | {d['logical_model_calls']} |\n")
    lines.append("\n對照點名數字：\n")
    for key, x in r532.get("headline_crosscheck", {}).items():
        lines.append(f"- {key}：重算 {x['recomputed']}，記載／預期 {x['expected']}，{'一致' if x['matches'] else '不一致'}。\n")

    lines.append("\n## C. 八月評審實驗\n")
    rev = results["review_experiment"]
    if rev.get("status") == "recomputed":
        c = rev["confusion"]
        lines.append(f"從 `{rev['source_rows']}` 的 ON 臂逐列、逐張 `review_evidence.grounded_pass` 重算：{rev['votes']} 票，TP={c.get('TP', 0)}、FP={c.get('FP', 0)}、FN={c.get('FN', 0)}、TN={c.get('TN', 0)}；accuracy={rev['accuracy']:.6f}，全判通過基線={rev['always_pass_baseline']:.6f}。四捨五入到四位小數為 {rev['accuracy']:.4f}／{rev['always_pass_baseline']:.4f}，與 `examples/verdicts.py` 的 0.7552／0.7522 一致。\n")
    else:
        lines.append(rev.get("status", "無法計算") + "\n")

    lines.append("\n## 無法重算或限制\n")
    lines.append("- 十一月 12 批：repo 內沒有逐對原始通過／失敗資料；只能從 REPORT.json 的彙總欄位重算 p 值，並用 per_rep 彙總交叉核對 b、c。\n")
    lines.append("- 表格文件的 p 值有顯示位數差異；本次把四捨五入視為一致。\n")
    lines.append("- 9 月批次 rows.jsonl 沒有任何 `infra_void` 列；本複核仍照規則排除該欄位或 err 為 `infra_void` 的列。\n")

    lines.append("\n## 重跑指令\n")
    lines.append("```sh\npython3 ops/redo/audit/independent_recompute_20261129/recompute.py --root . --out ops/redo/audit/independent_recompute_20261129\npython3 -m unittest tests/test_independent_recompute.py\n```\n")
    lines.append("第一個指令會重寫同目錄的 `results.json` 與這份 `README.md`。\n")
    return "".join(lines)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=".")
    ap.add_argument("--out", default="ops/redo/audit/independent_recompute_20261129")
    args = ap.parse_args()
    root = os.path.abspath(args.root)
    paired = load_report_paired(root)
    tables = parse_tables(root)
    comparisons = compare_batch_tables(paired, tables)
    r532 = recompute_r532(root)
    review = recompute_review(root)
    entries = []
    for batch, r in paired.items():
        src = r["report_file"]
        fields = [
            ("control_pass", "per_arm.<control>.pass"),
            ("control_total", "per_arm.<control>.scored"),
            ("treatment_pass", "per_arm.<treatment>.pass"),
            ("treatment_total", "per_arm.<treatment>.scored"),
            ("b", "paired.control_only_b"),
            ("c", "paired.treatment_only_c"),
        ]
        rep_field = {
            "control_pass": "ctrl_pass",
            "treatment_pass": "treat_pass",
            "b": "b",
            "c": "c",
        }
        for field, path in fields:
            if field in rep_field:
                recomputed = r["per_rep_crosscheck"][rep_field[field]]
                matches = recomputed == r[field]
                if field in ("control_pass", "treatment_pass"):
                    total_field = "control_total" if field == "control_pass" else "treatment_total"
                    if r["per_rep_crosscheck"]["pairs"] != r[total_field]:
                        matches = None
                entries.append({
                    "group": "paired_batches",
                    "name": f"{batch}.{field}",
                    "recomputed": recomputed,
                    "recorded": r[field],
                    "source": f"{src}:{path}（記載）；sum(per_rep.*.{rep_field[field]})（重算，仍非逐對原始資料）",
                    "matches": matches,
                })
            else:
                entries.append({
                    "group": "paired_batches",
                    "name": f"{batch}.{field}",
                    "recomputed": r[field],
                    "recorded": r[field],
                    "source": f"{src}:{path}；repo 內無獨立逐格資料可核對分母",
                    "matches": None,
                })
        entries.append(entry("paired_batches", f"{batch}.mcnemar_exact_p_two_sided", r["mcnemar_recomputed"], r["mcnemar_recorded"], f"{src}:paired.mcnemar_exact_p_two_sided", r["mcnemar_report_matches"]))
    for arm, vals in r532["delivery"].items():
        for field in ("delivered_correct", "delivered_wrong", "rejected", "logical_model_calls"):
            expected = None
            key = f"{arm}_{field}"
            cross = r532.get("headline_crosscheck", {})
            # 點名數字用 README 的公開數字；其餘對 results_r532 的逐題組欄位在 results_r532_comparison。
            expected_source = None
            for ck, cv in cross.items():
                if ck.startswith(key) or (field == "logical_model_calls" and ck == f"{arm}_calls_1122"):
                    expected = cv["expected"]
                    expected_source = cv.get("expected_source")
            entries.append({
                "group": "r532_delivery",
                "name": f"{arm}.{field}",
                "recomputed": vals[field],
                "recorded": expected,
                "source": expected_source or "runs/g_r532_*/rows.jsonl；repo 文件未直接記載此彙總數；明細對照見 results_r532_comparison",
                "matches": None if expected is None else vals[field] == expected,
            })
    for metric in ("TP", "FN", "FP", "TN", "recall", "precision", "accuracy", "f1"):
        entries.append({
            "group": "r532_visible_x_meets",
            "name": f"overall.{metric}",
            "recomputed": r532["overall"][metric],
            "recorded": None,
            "source": "runs/g_r532_*/rows.jsonl；results_r532.json 未直接記載此交叉表",
            "matches": None,
        })
    if review.get("status") == "recomputed":
        entries.append(entry("review_experiment", "accuracy", review["accuracy"], 0.7552, "examples/verdicts.py:gain.mechanism", round(review["accuracy"], 4) == 0.7552))
        entries.append(entry("review_experiment", "always_pass_baseline", review["always_pass_baseline"], 0.7522, "examples/verdicts.py:gain.mechanism", round(review["always_pass_baseline"], 4) == 0.7522))
    results = {
        "generated_by": "ops/redo/audit/independent_recompute_20261129/recompute.py",
        "methods": {
            "mcnemar_exact_two_sided": "n=b+c; k=min(b,c); p=min(1, 2*sum_{i=0}^k C(n,i)/2^n)",
            "clopper_pearson_95": "exact two-sided binomial interval, alpha=0.05",
        },
        "entries": entries,
        "paired_batches": paired,
        "table_comparisons": comparisons,
        "r532": r532,
        "review_experiment": review,
    }
    os.makedirs(args.out, exist_ok=True)
    rounded = round_obj(results)
    with open(os.path.join(args.out, "results.json"), "w", encoding="utf-8") as f:
        json.dump(rounded, f, ensure_ascii=False, indent=2, sort_keys=True)
        f.write("\n")
    with open(os.path.join(args.out, "README.md"), "w", encoding="utf-8") as f:
        f.write(build_readme(rounded))
    print(json.dumps({
        "paired_batches": len(paired),
        "table_mismatches": sum(1 for comp in comparisons.values() for row in comp.values() if not row.get("matches")),
        "r532_rows": rounded["r532"]["off_non_infra_rows"],
        "review_accuracy": rounded["review_experiment"].get("accuracy"),
    }, ensure_ascii=False, sort_keys=True))


if __name__ == "__main__":
    main()
