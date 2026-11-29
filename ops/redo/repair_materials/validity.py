"""Answer-key validity checks for repair materials.

Outputs are value-free: pattern tables contain abstract shapes, synthetic-control
reports contain counts and hashed control keys, and sampling lists contain HMAC row
keys rather than row ids, answer values, or candidate values.
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import hmac
import json
import re
from collections import Counter, defaultdict
from decimal import Decimal
from pathlib import Path
from typing import Any

try:
    from .generator import (
        SCALE_FACTORS,
        SCALE_WORDS,
        parse_count_answer,
        parse_date_answer,
        parse_isin_answer,
        parse_money_answer,
        parse_quantity_answer,
        parse_traded_as_answer,
        render_date_components,
        render_money_components,
        render_quantity_components,
    )
    from .scorer_v2 import compare_answer_v2
except ImportError:  # direct script execution
    from generator import (  # type: ignore
        SCALE_FACTORS,
        SCALE_WORDS,
        parse_count_answer,
        parse_date_answer,
        parse_isin_answer,
        parse_money_answer,
        parse_quantity_answer,
        parse_traded_as_answer,
        render_date_components,
        render_money_components,
        render_quantity_components,
    )
    from scorer_v2 import compare_answer_v2  # type: ignore

ARTIFACT_RE = re.compile(
    r"(?:\byears?\s+ago\b|\baged\s+\d+\b|\bindex\s+component\b|\bcomponent\b|\[\s*(?:\d+|[a-z])\s*\])",
    re.IGNORECASE,
)
INTEGER_PAIR_RE = re.compile(r"^(\d+)\s*\((\d+)\)$")


def _decimal(text: Any) -> Decimal | None:
    try:
        return Decimal(str(text).replace(",", ""))
    except Exception:
        return None


def _scaled_value(components: dict[str, Any]) -> Decimal | None:
    amount = _decimal(components.get("amount"))
    if amount is None:
        return None
    scale = str(components.get("scale") or "").lower()
    factor = SCALE_FACTORS.get(scale)
    if factor is None:
        return None
    return amount * factor


def _norm_period(value: Any) -> str:
    return re.sub(r"\s+", " ", str(value or "").strip().lower())


def compare_answer(answer: dict[str, Any], candidate: str, *, scorer_version: str = "v2.1") -> dict[str, Any]:
    """Compare through the frozen scorer implementation, not a local lookalike.

    ``v2.1`` is the primary formal-batch scorer.  ``v2`` remains selectable for
    the pre-registered sensitivity analysis.  The return object is the scorer's
    four-state verdict object (`correct`, `wrong`, `wrong_incomplete`, or
    `parse_error`) plus its abstract mismatch/missing dimensions.
    """
    return compare_answer_v2(answer, candidate, scorer_version=scorer_version)


def render_answer(answer: dict[str, Any]) -> str:
    kind = answer.get("kind")
    comp = answer.get("components") or {}
    if kind == "money":
        return render_money_components(comp)
    if kind == "date":
        return render_date_components(
            int(comp["year"]), comp.get("month"), comp.get("day")
        )
    if kind == "quantity":
        return render_quantity_components(comp)
    if kind == "count":
        out = str(comp.get("amount") or "")
        if comp.get("scale"):
            out += f" {comp['scale']}"
        if comp.get("period"):
            out += f" ({comp['period']})"
        return out
    if kind == "integer_pair":
        return f"{comp['apps']} ({comp['goals']})"
    return str(answer.get("display") or "")


def _mutate_period(period: Any) -> str:
    text = str(period or "2000")
    m = re.search(r"\d{4}", text)
    if not m:
        return text + " 2000"
    return text[: m.start()] + str(int(m.group(0)) + 1) + text[m.end() :]


def synthetic_controls_for_answer(answer: dict[str, Any]) -> list[dict[str, str]]:
    """Build abstractly named must-same/must-differ controls for one answer key."""
    kind = answer.get("kind")
    base = copy.deepcopy(answer.get("components") or {})
    controls: list[dict[str, str]] = []

    def add(
        name: str,
        candidate: str,
        expectation: str,
        expectation_by_version: dict[str, str] | None = None,
    ) -> None:
        row = {"name": name, "candidate": candidate, "expectation": expectation}
        if expectation_by_version:
            row["expectation_by_version"] = dict(expectation_by_version)
        controls.append(row)

    exact = render_answer(answer)
    add("exact_display", exact, "must_same")

    if kind == "integer_pair":
        apps = base["apps"]
        goals = base["goals"]
        add("spacing_equivalent", f"{apps}({goals})", "must_same")
        add("and_connector_equivalent", f"{apps} and ({goals})", "must_same")
        add("bold_components_equivalent", f"**{apps}** and **({goals})**", "must_same")
        add(
            "comma_equivalent_v21",
            f"{apps}, ({goals})",
            "must_same",
            {"v2.1": "must_same", "v2": "must_differ"},
        )
        add("comma_and_mixed_shape", f"{apps}, and ({goals})", "must_differ")
        add("malformed_bold_shape", f"{apps}** and **({goals})", "must_differ")
        add("missing_goals", str(apps), "must_differ")
        add("role_reversal", f"{goals} ({apps})", "must_differ")
        add("negative_sign", f"-{apps} ({goals})", "must_differ")
        return controls

    if kind == "identifier_set":
        if "listings" in base and len(base["listings"]) > 1:
            reordered = list(reversed(base["listings"]))
            rendered = "; ".join(f"{x['exchange']}: {x['ticker']}" for x in reordered)
            add("reordered_set_equivalent", rendered, "must_same")
            missing = base["listings"][:-1]
            rendered_missing = "; ".join(f"{x['exchange']}: {x['ticker']}" for x in missing)
            add("missing_required_element", rendered_missing, "must_differ")
        elif "isins" in base and len(base["isins"]) > 1:
            add("reordered_set_equivalent", "; ".join(reversed(base["isins"])), "must_same")
            add("missing_required_element", "; ".join(base["isins"][:-1]), "must_differ")
        mutated = exact[:-1] + ("Z" if not exact.endswith("Z") else "Y")
        add("identifier_character_wrong", mutated, "must_differ")
        return controls

    comp = copy.deepcopy(base)
    if kind in {"money", "quantity", "count"}:
        scale = str(comp.get("scale") or "")
        comp["scale"] = "billion" if scale != "billion" else "million"
        if kind == "money":
            add("scale_wrong", render_money_components(comp), "must_differ")
        elif kind == "quantity":
            add("scale_wrong", render_quantity_components(comp), "must_differ")
        else:
            rendered = str(comp.get("amount") or "") + f" {comp['scale']}"
            if comp.get("period"):
                rendered += f" ({comp['period']})"
            add("scale_wrong", rendered, "must_differ")

    if kind == "money":
        comp = copy.deepcopy(base)
        comp["currency"] = "EUR" if comp.get("currency") != "EUR" else "USD"
        add("currency_wrong", render_money_components(comp), "must_differ")

    if kind in {"money", "quantity"}:
        comp = copy.deepcopy(base)
        comp["sign"] = "positive" if comp.get("sign") == "negative" else "negative"
        rendered = render_money_components(comp) if kind == "money" else render_quantity_components(comp)
        add("sign_flipped", rendered, "must_differ")

        comp = copy.deepcopy(base)
        comp["period"] = _mutate_period(comp.get("period"))
        rendered = render_money_components(comp) if kind == "money" else render_quantity_components(comp)
        add("period_wrong", rendered, "must_differ")

    if kind == "quantity":
        comp = copy.deepcopy(base)
        comp["unit"] = "kg" if comp.get("unit") != "kg" else "km"
        comp["percent"] = comp["unit"] == "%"
        add("unit_wrong", render_quantity_components(comp), "must_differ")
        comp = copy.deepcopy(base)
        if comp.get("percent"):
            comp["unit"] = "kg"
            comp["percent"] = False
        else:
            comp["unit"] = "%"
            comp["percent"] = True
        add("percent_wrong", render_quantity_components(comp), "must_differ")

    if kind == "date":
        comp = copy.deepcopy(base)
        comp["year"] = int(comp["year"]) + 1
        add("year_wrong", render_date_components(comp["year"], comp.get("month"), comp.get("day")), "must_differ")
        if comp.get("month") is not None:
            comp = copy.deepcopy(base)
            comp["month"] = (int(comp["month"]) % 12) + 1
            add("month_wrong", render_date_components(comp["year"], comp.get("month"), comp.get("day")), "must_differ")

    if kind == "count":
        comp = copy.deepcopy(base)
        amount = _decimal(comp.get("amount"))
        comp["amount"] = str(amount + 1) if amount is not None else "0"
        rendered = str(comp.get("amount") or "")
        if comp.get("scale"):
            rendered += f" {comp['scale']}"
        if comp.get("period"):
            rendered += f" ({comp['period']})"
        add("amount_wrong", rendered, "must_differ")

    return controls


def field_key(claim: dict[str, Any]) -> str:
    label = str(claim.get("label") or "unknown")
    label = re.sub(r"\s+\(\d+\)$", "", label)
    return f"{claim.get('structure_type', 'unknown')}::{label}::{(claim.get('answer') or {}).get('kind', 'unknown')}"


def abstract_shape(answer: dict[str, Any]) -> dict[str, Any]:
    comp = answer.get("components") or {}
    return {
        "kind": answer.get("kind"),
        "unit": answer.get("unit", "n/a"),
        "scale_present": bool(comp.get("scale")),
        "currency_present": bool(comp.get("currency")),
        "period_present": bool(comp.get("period")),
        "sign": answer.get("sign", "n/a"),
        "percent": answer.get("percent", "n/a"),
        "precision": answer.get("precision", "n/a"),
        "required_count": len(answer.get("required_set") or []),
    }


def build_pattern_table(manifest: dict[str, Any]) -> list[dict[str, Any]]:
    grouped: dict[str, dict[str, Any]] = {}
    for set_entry in manifest.get("sets", []):
        for claim in set_entry.get("claims", []):
            key = field_key(claim)
            row = grouped.setdefault(
                key,
                {
                    "field_key": key,
                    "structure_type": claim.get("structure_type"),
                    "kind": (claim.get("answer") or {}).get("kind"),
                    "count": 0,
                    "shape": abstract_shape(claim.get("answer") or {}),
                    "artifact_hits": 0,
                },
            )
            row["count"] += 1
            if ARTIFACT_RE.search(str((claim.get("answer") or {}).get("display") or "")):
                row["artifact_hits"] += 1
    return sorted(grouped.values(), key=lambda r: str(r["field_key"]))


def _control_hmac(salt: str, claim_id: str, control_name: str) -> str:
    return hmac.new(
        salt.encode("utf-8"), f"{claim_id}|{control_name}".encode("utf-8"), hashlib.sha256
    ).hexdigest()


def _control_expectation(control: dict[str, Any], scorer_version: str) -> str:
    by_version = control.get("expectation_by_version") or {}
    return str(by_version.get(scorer_version) or control["expectation"])


def _run_synthetic_controls_one_version(
    manifest: dict[str, Any],
    *,
    salt: str,
    scorer_version: str,
) -> dict[str, Any]:
    counts: Counter[str] = Counter()
    failures: list[dict[str, str]] = []
    by_control: Counter[str] = Counter()
    for set_entry in manifest.get("sets", []):
        set_name = str(set_entry.get("set"))
        for claim in set_entry.get("claims", []):
            cid = str(claim.get("id"))
            answer = claim.get("answer") or {}
            for control in synthetic_controls_for_answer(answer):
                result = compare_answer(answer, control["candidate"], scorer_version=scorer_version)
                verdict = result["verdict"]
                expected = _control_expectation(control, scorer_version)
                ok = (expected == "must_same" and verdict == "correct") or (
                    expected == "must_differ" and verdict != "correct"
                )
                counts["total"] += 1
                counts[expected] += 1
                by_control[control["name"]] += 1
                if ok:
                    counts["passed"] += 1
                else:
                    counts["failed"] += 1
                    failures.append(
                        {
                            "control_hmac": _control_hmac(salt, f"{set_name}:{cid}", control["name"]),
                            "control": control["name"],
                            "expected": expected,
                            "verdict": verdict,
                            "mismatches": ",".join(result.get("mismatches") or []),
                        }
                    )
    return {
        "total": counts["total"],
        "must_same": counts["must_same"],
        "must_differ": counts["must_differ"],
        "passed": counts["passed"],
        "failed": counts["failed"],
        "by_control": dict(sorted(by_control.items())),
        "failures": failures,
    }


def run_synthetic_controls(manifest: dict[str, Any], *, salt: str) -> dict[str, Any]:
    """Run controls through the real v2.1 scorer and the v2 sensitivity scorer."""
    versions = {
        version: _run_synthetic_controls_one_version(manifest, salt=salt, scorer_version=version)
        for version in ("v2.1", "v2")
    }
    primary = versions["v2.1"]
    return {
        "total": primary["total"],
        "must_same": primary["must_same"],
        "must_differ": primary["must_differ"],
        "passed": primary["passed"],
        "failed": primary["failed"],
        "by_control": primary["by_control"],
        "failures": primary["failures"],
        "primary_version": "v2.1",
        "versions": versions,
    }


def make_sampling_plan(
    rows: list[dict[str, Any]],
    *,
    salt: str,
    per_verdict: int = 20,
) -> list[dict[str, str]]:
    grouped: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        field = str(row.get("field") or "unknown")
        verdict = str(row.get("scorer_verdict") or "unknown")
        grouped[(field, verdict)].append(row)

    out: list[dict[str, str]] = []
    for (field, verdict), items in sorted(grouped.items()):
        def order_key(row: dict[str, Any]) -> str:
            row_id = str(row.get("row_id") or "")
            return hmac.new(
                salt.encode("utf-8"), f"order|{field}|{verdict}|{row_id}".encode("utf-8"), hashlib.sha256
            ).hexdigest()

        for row in sorted(items, key=order_key)[:per_verdict]:
            row_id = str(row.get("row_id") or "")
            key = hmac.new(
                salt.encode("utf-8"), f"row|{row_id}".encode("utf-8"), hashlib.sha256
            ).hexdigest()
            out.append({"hmac_row_key": key, "field": field, "scorer_verdict": verdict})
    return out


def scorer_error_rates(rows: list[dict[str, Any]]) -> dict[str, Any]:
    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        grouped[str(row.get("field") or "unknown")].append(row)

    fields: dict[str, Any] = {}
    over: list[str] = []
    for field, items in sorted(grouped.items()):
        human_correct = [r for r in items if r.get("human_verdict") == "correct"]
        human_wrong = [r for r in items if r.get("human_verdict") == "wrong"]
        false_reject = sum(1 for r in human_correct if r.get("scorer_verdict") != "correct")
        false_accept = sum(1 for r in human_wrong if r.get("scorer_verdict") == "correct")
        fr_rate = false_reject / len(human_correct) if human_correct else None
        fa_rate = false_accept / len(human_wrong) if human_wrong else None
        worst = max(x for x in (fr_rate, fa_rate) if x is not None) if (fr_rate is not None or fa_rate is not None) else None
        fields[field] = {
            "samples": len(items),
            "human_correct": len(human_correct),
            "human_wrong": len(human_wrong),
            "false_reject_rate": fr_rate,
            "false_accept_rate": fa_rate,
        }
        if worst is not None and worst > 0.05:
            over.append(field)
    return {"fields": fields, "fields_over_5pct": over}


def write_validity_outputs(
    manifest: dict[str, Any],
    rows: list[dict[str, Any]],
    out_dir: Path,
    *,
    salt: str,
) -> dict[str, Any]:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    patterns = build_pattern_table(manifest)
    controls = run_synthetic_controls(manifest, salt=salt)
    sampling = make_sampling_plan(rows, salt=salt)
    errors = scorer_error_rates(rows)
    summary = {
        "schema": "vacant.repair.validity_summary/1",
        "fields": len(patterns),
        "artifact_hits": sum(row["artifact_hits"] for row in patterns),
        "synthetic_controls_failed": controls["failed"],
        "fields_over_5pct": errors["fields_over_5pct"],
        "parse_error_rows": sum(1 for r in rows if r.get("scorer_verdict") == "parse_error"),
    }
    payloads = {
        "field_pattern_table.json": patterns,
        "synthetic_controls.json": controls,
        "sampling_list.json": sampling,
        "scorer_error_rates.json": errors,
        "summary.json": summary,
    }
    for name, payload in payloads.items():
        (out_dir / name).write_text(
            json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
    return summary


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--manifest", type=Path, required=True)
    ap.add_argument("--rows", type=Path, required=True, help="JSON rows with row_id, field, scorer_verdict, human_verdict")
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--salt", required=True)
    args = ap.parse_args(argv)
    manifest = json.loads(args.manifest.read_text(encoding="utf-8"))
    rows = json.loads(args.rows.read_text(encoding="utf-8"))
    summary = write_validity_outputs(manifest, rows, args.out, salt=args.salt)
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    return 0 if summary["synthetic_controls_failed"] == 0 and not summary["fields_over_5pct"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
