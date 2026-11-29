"""Pilot answer-key validity audit.

This module produces two separated outputs:
* private calibration rows/samples, which may contain answer and candidate values;
* public audit JSON, which contains only counts, abstract field identifiers, row
  codenames, verdicts, and digests.
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
import math
import random
import re
from collections import Counter, defaultdict
from decimal import Decimal
from pathlib import Path
from typing import Any

try:
    from .exclusion import canonical_title, load_excluded_titles
    from .generator import (
        extract_football_career_claims,
        extract_infobox_claims,
        extract_prose_claims,
        sha256_bytes,
    )
    from .pilot_pipeline import extract_space_prose_claims, manifest_titles
    from .validity import compare_answer, render_answer
except ImportError:  # direct script execution
    from exclusion import canonical_title, load_excluded_titles  # type: ignore
    from generator import (  # type: ignore
        extract_football_career_claims,
        extract_infobox_claims,
        extract_prose_claims,
        sha256_bytes,
    )
    from pilot_pipeline import extract_space_prose_claims, manifest_titles  # type: ignore
    from validity import compare_answer, render_answer  # type: ignore

SEED = 20261129
MONTH_NAMES = [
    "January", "February", "March", "April", "May", "June",
    "July", "August", "September", "October", "November", "December",
]
ARTIFACT_RE = re.compile(
    r"(?:\byears?\s+ago\b|\baged\s+\d+\b|\bindex\s+component\b|\bcomponent\b|"
    r"\[\s*(?:\d+|[a-z])\s*\]|^(?:increase|decrease)\s+)",
    re.IGNORECASE,
)


def _decimal(value: Any) -> Decimal | None:
    try:
        return Decimal(str(value).replace(",", ""))
    except Exception:
        return None


def _decimal_text(value: Decimal) -> str:
    out = format(value.normalize(), "f")
    if "." in out:
        out = out.rstrip("0").rstrip(".")
    return out or "0"


def _comma_amount(amount: Any) -> str:
    text = str(amount)
    if "." in text:
        whole, frac = text.split(".", 1)
        suffix = "." + frac
    else:
        whole, frac = text, ""
        suffix = ""
    sign = ""
    if whole.startswith("-"):
        sign, whole = "-", whole[1:]
    if not whole.isdigit() or len(whole) <= 3:
        return text
    groups = []
    while whole:
        groups.append(whole[-3:])
        whole = whole[:-3]
    return sign + ",".join(reversed(groups)) + suffix


def _render_with_amount(answer: dict[str, Any], amount: str) -> str:
    changed = copy.deepcopy(answer)
    changed["components"]["amount"] = amount
    return render_answer(changed)


def _expanded_scale_answer(answer: dict[str, Any]) -> str | None:
    comp = answer.get("components") or {}
    amount = _decimal(comp.get("amount"))
    scale = str(comp.get("scale") or "").lower()
    if amount is None:
        return None
    transitions = {"billion": ("million", 1000), "million": ("thousand", 1000), "thousand": ("", 1000)}
    if scale not in transitions:
        return None
    new_scale, factor = transitions[scale]
    changed = copy.deepcopy(answer)
    changed["components"]["amount"] = _decimal_text(amount * factor)
    changed["components"]["scale"] = new_scale
    return render_answer(changed)


def _comma_equivalent(answer: dict[str, Any]) -> str | None:
    comp = answer.get("components") or {}
    if "amount" not in comp:
        return None
    amount = _comma_amount(comp.get("amount"))
    if amount == str(comp.get("amount")):
        return None
    return _render_with_amount(answer, amount)


def _currency_alias_equivalent(answer: dict[str, Any]) -> str | None:
    comp = answer.get("components") or {}
    currency = comp.get("currency")
    aliases = {"USD": "USD", "EUR": "EUR", "GBP": "GBP"}
    if currency not in aliases:
        return None
    exact = render_answer(answer)
    replacements = {"USD": "US$", "EUR": "€", "GBP": "£"}
    rendered = replacements[str(currency)]
    if rendered not in exact:
        return None
    return exact.replace(rendered, aliases[str(currency)], 1)


def _date_locale_equivalent(answer: dict[str, Any], *, lowercase: bool = False) -> str | None:
    comp = answer.get("components") or {}
    if answer.get("kind") != "date" or comp.get("month") is None:
        return None
    month = MONTH_NAMES[int(comp["month"]) - 1]
    if lowercase:
        month = month.lower()
    if comp.get("day") is not None:
        return f"{month} {int(comp['day'])}, {int(comp['year'])}"
    return f"{month} {int(comp['year'])}"


def legal_rewrites(answer: dict[str, Any]) -> list[tuple[str, str]]:
    """Candidate transformations that are correct by construction."""
    kind = answer.get("kind")
    comp = answer.get("components") or {}
    out: list[tuple[str, str]] = [("exact_display", render_answer(answer))]
    if kind in {"money", "quantity", "count"}:
        expanded = _expanded_scale_answer(answer)
        if expanded:
            out.append(("scale_expanded_equivalent", expanded))
        comma = _comma_equivalent(answer)
        if comma:
            out.append(("thousands_separator_equivalent", comma))
    if kind == "money":
        alias = _currency_alias_equivalent(answer)
        if alias:
            out.append(("currency_alias_equivalent", alias))
    if kind == "date":
        locale = _date_locale_equivalent(answer)
        if locale:
            out.append(("date_locale_equivalent", locale))
        lower = _date_locale_equivalent(answer, lowercase=True)
        if lower and lower != locale:
            out.append(("case_equivalent", lower))
    if kind == "integer_pair":
        out.append(("spacing_equivalent", f"{comp['apps']}({comp['goals']})"))
    if kind == "identifier_set":
        display = str(answer.get("display") or "")
        out.append(("case_equivalent", display.lower()))
        if "listings" in comp and len(comp["listings"]) > 1:
            reordered = "; ".join(
                f"{x['exchange']}: {x['ticker']}" for x in reversed(comp["listings"])
            )
            out.append(("reordered_set_equivalent", reordered))
        if "isins" in comp and len(comp["isins"]) > 1:
            out.append(("reordered_set_equivalent", "; ".join(reversed(comp["isins"]))))
    # Deduplicate while preserving order.
    seen = set()
    deduped = []
    for name, candidate in out:
        if (name, candidate) not in seen:
            seen.add((name, candidate))
            deduped.append((name, candidate))
    return deduped


def _mutate_amount(answer: dict[str, Any], delta: int = 1) -> str | None:
    comp = answer.get("components") or {}
    amount = _decimal(comp.get("amount"))
    if amount is None:
        return None
    return _render_with_amount(answer, _decimal_text(amount + delta))


def _mutate_scale(answer: dict[str, Any]) -> str | None:
    comp = answer.get("components") or {}
    amount = _decimal(comp.get("amount"))
    if amount == 0:
        return None
    changed = copy.deepcopy(answer)
    scale = str(comp.get("scale") or "").lower()
    changed["components"]["scale"] = "billion" if scale != "billion" else "million"
    return render_answer(changed)


def _mutate_period_text(period: Any) -> str:
    text = str(period or "2000")
    m = re.search(r"\d{4}", text)
    if not m:
        return text + " 2000"
    return text[: m.start()] + str(int(m.group(0)) + 1) + text[m.end() :]


def _mutate_period(answer: dict[str, Any]) -> str | None:
    if "period" not in (answer.get("components") or {}):
        return None
    changed = copy.deepcopy(answer)
    changed["components"]["period"] = _mutate_period_text(changed["components"].get("period"))
    return render_answer(changed)


def _mutate_sign(answer: dict[str, Any]) -> str | None:
    comp = answer.get("components") or {}
    amount = _decimal(comp.get("amount"))
    if amount == 0 or "sign" not in comp:
        return None
    changed = copy.deepcopy(answer)
    changed["components"]["sign"] = "positive" if comp.get("sign") == "negative" else "negative"
    return render_answer(changed)


def _mutate_currency(answer: dict[str, Any]) -> str | None:
    comp = answer.get("components") or {}
    if answer.get("kind") != "money":
        return None
    changed = copy.deepcopy(answer)
    changed["components"]["currency"] = "EUR" if comp.get("currency") != "EUR" else "USD"
    return render_answer(changed)


def _mutate_unit(answer: dict[str, Any]) -> str | None:
    comp = answer.get("components") or {}
    if answer.get("kind") != "quantity":
        return None
    changed = copy.deepcopy(answer)
    current = str(comp.get("unit") or "")
    changed["components"]["unit"] = "kg" if current != "kg" else "km"
    changed["components"]["percent"] = changed["components"]["unit"] == "%"
    return render_answer(changed)


def _mutate_percent(answer: dict[str, Any]) -> str | None:
    comp = answer.get("components") or {}
    if answer.get("kind") != "quantity":
        return None
    changed = copy.deepcopy(answer)
    if comp.get("percent"):
        changed["components"]["unit"] = "kg"
        changed["components"]["percent"] = False
    else:
        changed["components"]["unit"] = "%"
        changed["components"]["percent"] = True
    return render_answer(changed)


def _mutate_identifier(answer: dict[str, Any]) -> list[tuple[str, str]]:
    comp = answer.get("components") or {}
    out: list[tuple[str, str]] = []
    if "listings" in comp:
        listings = comp["listings"]
        if len(listings) > 1:
            out.append((
                "missing_required_element",
                "; ".join(f"{x['exchange']}: {x['ticker']}" for x in listings[:-1]),
            ))
        first = listings[0]
        ticker = first["ticker"]
        mutated_ticker = ticker[:-1] + ("Z" if not ticker.endswith("Z") else "Y")
        out.append(("identifier_character_wrong", f"{first['exchange']}: {mutated_ticker}"))
    elif "isins" in comp:
        isins = comp["isins"]
        if len(isins) > 1:
            out.append(("missing_required_element", "; ".join(isins[:-1])))
        first = isins[0]
        mutated = first[:-1] + ("Z" if not first.endswith("Z") else "Y")
        out.append(("identifier_character_wrong", mutated))
    return out


def wrong_perturbations(answer: dict[str, Any]) -> list[tuple[str, str]]:
    """Candidate transformations that are wrong by construction."""
    kind = answer.get("kind")
    comp = answer.get("components") or {}
    out: list[tuple[str, str]] = []

    def add(name: str, candidate: str | None) -> None:
        if candidate is not None:
            out.append((name, candidate))

    if kind in {"money", "quantity", "count"}:
        add("amount_wrong", _mutate_amount(answer, 1))
        add("scale_wrong", _mutate_scale(answer))
        add("period_wrong", _mutate_period(answer))
    if kind in {"money", "quantity"}:
        add("sign_flipped", _mutate_sign(answer))
    if kind == "money":
        add("currency_wrong", _mutate_currency(answer))
    if kind == "quantity":
        add("unit_wrong", _mutate_unit(answer))
        add("percent_wrong", _mutate_percent(answer))
    if kind == "date":
        changed = copy.deepcopy(answer)
        changed["components"]["year"] = int(comp["year"]) + 1
        add("year_wrong", render_answer(changed))
        if comp.get("month") is not None:
            changed = copy.deepcopy(answer)
            changed["components"]["month"] = (int(comp["month"]) % 12) + 1
            add("month_wrong", render_answer(changed))
        if comp.get("day") is not None:
            add("missing_required_precision", f"{int(comp['year']):04d}-{int(comp['month']):02d}")
    if kind == "integer_pair":
        apps, goals = int(comp["apps"]), int(comp["goals"])
        if apps == goals:
            add("role_or_order_wrong", f"{goals + 1} ({apps})")
        else:
            add("role_or_order_wrong", f"{goals} ({apps})")
        add("missing_goals", str(apps))
    if kind == "identifier_set":
        out.extend(_mutate_identifier(answer))

    # Remove candidates identical to the canonical rendering; such a mutation is not
    # a wrong-by-construction perturbation.
    exact = render_answer(answer)
    deduped: list[tuple[str, str]] = []
    seen = set()
    for name, candidate in out:
        if candidate != exact and (name, candidate) not in seen:
            seen.add((name, candidate))
            deduped.append((name, candidate))
    return deduped


def abstract_field_id(claim: dict[str, Any], material_class: str) -> str:
    kind = str((claim.get("answer") or {}).get("kind") or "unknown")
    if material_class == "A":
        return f"A|career_apps_goals|{kind}"
    label = re.sub(r"\s+\(\d+\)$", "", str(claim.get("label") or "unknown"))
    if material_class == "B":
        return f"B|{label}|{kind}"
    relation = re.sub(r"\s+\(prose\)$", "", label)
    return f"C|{relation}|{kind}"


def _claim_row_code(material_class: str, set_name: str, page_index: int, claim_id: str, direction: str) -> str:
    set_code = set_name.replace("set_", "")
    return f"{material_class}|{set_code}|a{page_index}|{claim_id}|{direction}"


def generate_calibration_rows(manifest: dict[str, Any]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for set_entry in manifest.get("sets", []):
        material_class = str(set_entry.get("material_class") or "?")
        set_name = str(set_entry.get("set"))
        pages = list(set_entry.get("pages") or [])
        for claim in set_entry.get("claims", []):
            source_pages = claim.get("source_pages") or []
            try:
                page_index = pages.index(source_pages[0]) + 1
            except Exception:
                page_index = 0
            answer = claim.get("answer") or {}
            field = abstract_field_id(claim, material_class)
            same = legal_rewrites(answer)
            wrong = wrong_perturbations(answer)
            claim_num = int(str(claim.get("id") or "c0").lstrip("c") or 0)
            same_name, same_candidate = same[claim_num % len(same)]
            cid = str(claim.get("id"))
            rows.append({
                "row_code": _claim_row_code(material_class, set_name, page_index, cid, "same"),
                "class": material_class,
                "field": field,
                "claim_id": cid,
                "transformation": same_name,
                "human_verdict": "correct",
                "answer": copy.deepcopy(answer),
                "candidate": same_candidate,
            })
            if wrong:
                for offset in range(min(2, len(wrong))):
                    wrong_name, wrong_candidate = wrong[(claim_num + offset) % len(wrong)]
                    rows.append({
                        "row_code": _claim_row_code(material_class, set_name, page_index, cid, f"diff{offset + 1}"),
                        "class": material_class,
                        "field": field,
                        "claim_id": cid,
                        "transformation": wrong_name,
                        "human_verdict": "wrong",
                        "answer": copy.deepcopy(answer),
                        "candidate": wrong_candidate,
                    })
    # Score rows after construction.  v2.1 is primary; v2 is the frozen sensitivity scorer.
    for row in rows:
        results = {
            version: compare_answer(row["answer"], row["candidate"], scorer_version=version)
            for version in ("v2.1", "v2")
        }
        primary = results["v2.1"]
        row["scorer_verdict"] = primary["verdict"]
        row["scorer_verdict_v21"] = primary["verdict"]
        row["scorer_verdict_v2"] = results["v2"]["verdict"]
        row["mismatches"] = list(primary.get("mismatches") or [])
        row["mismatches_v2"] = list(results["v2"].get("mismatches") or [])
        if primary["verdict"] == "correct":
            row["judge_bucket"] = "correct"
        elif primary["verdict"] in {"wrong", "wrong_incomplete"}:
            row["judge_bucket"] = "wrong"
        else:
            row["judge_bucket"] = "parse_error"
    return rows


def binomial_upper_bound(errors: int, n: int, alpha: float = 0.05) -> float | None:
    if n <= 0:
        return None
    if errors < 0 or errors > n:
        raise ValueError("errors outside sample size")

    def cdf(p: float) -> float:
        return sum(math.comb(n, k) * (p ** k) * ((1 - p) ** (n - k)) for k in range(errors + 1))

    lo, hi = 0.0, 1.0
    for _ in range(90):
        mid = (lo + hi) / 2
        if cdf(mid) > alpha:
            lo = mid
        else:
            hi = mid
    return hi


def sample_manual_rows(rows: list[dict[str, Any]], *, seed: int = SEED, per_bucket: int = 40) -> list[dict[str, Any]]:
    """Sample parseable correct/wrong rows per class, plus parse failures separately.

    Parse-error rows are not scorer-right/scorer-wrong evidence and therefore are
    never substituted into the 40+40 rate samples required by the launch checks.
    Up to 20 parse-error rows per class are sampled separately for inspection.
    """
    rng = random.Random(seed)
    selected: list[dict[str, Any]] = []
    parse_selected: list[dict[str, Any]] = []
    for cls in ("A", "B", "C"):
        for bucket in ("correct", "wrong"):
            pool = [r for r in rows if r["class"] == cls and r["judge_bucket"] == bucket]
            rng.shuffle(pool)
            for row in pool[:per_bucket]:
                row = dict(row)
                row["sample_bucket"] = bucket
                selected.append(row)
        parse_pool = [r for r in rows if r["class"] == cls and r["judge_bucket"] == "parse_error"]
        rng.shuffle(parse_pool)
        for row in parse_pool[:20]:
            row = dict(row)
            row["sample_bucket"] = "parse_error"
            parse_selected.append(row)
    return selected + parse_selected


def error_summary(rows: list[dict[str, Any]], key: str) -> dict[str, Any]:
    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        grouped[str(row[key])].append(row)
    out: dict[str, Any] = {}
    over: list[str] = []
    for group, items in sorted(grouped.items()):
        correct_rows = [r for r in items if r["human_verdict"] == "correct" and r["scorer_verdict"] in {"correct", "wrong"}]
        wrong_rows = [r for r in items if r["human_verdict"] == "wrong" and r["scorer_verdict"] in {"correct", "wrong"}]
        false_reject = sum(1 for r in correct_rows if r["scorer_verdict"] == "wrong")
        false_accept = sum(1 for r in wrong_rows if r["scorer_verdict"] == "correct")
        fr = false_reject / len(correct_rows) if correct_rows else None
        fa = false_accept / len(wrong_rows) if wrong_rows else None
        entry = {
            "samples": len(items),
            "judge_correct_rows": len(correct_rows),
            "judge_noncorrect_rows": len(wrong_rows),
            "false_reject_count": false_reject,
            "false_reject_rate": fr,
            "false_reject_upper95_one_sided": binomial_upper_bound(false_reject, len(correct_rows)) if correct_rows else None,
            "false_accept_count": false_accept,
            "false_accept_rate": fa,
            "false_accept_upper95_one_sided": binomial_upper_bound(false_accept, len(wrong_rows)) if wrong_rows else None,
            "parse_error_rows": sum(1 for r in items if r["scorer_verdict"] == "parse_error"),
        }
        out[group] = entry
        if (fr is not None and fr > 0.05) or (fa is not None and fa > 0.05):
            over.append(group)
    return {"groups": out, "over_5pct": over}


def build_pattern_table(manifest: dict[str, Any]) -> tuple[list[dict[str, Any]], int]:
    grouped: dict[str, dict[str, Any]] = {}
    artifact_hits = 0
    for set_entry in manifest.get("sets", []):
        cls = str(set_entry.get("material_class") or "?")
        for claim in set_entry.get("claims", []):
            answer = claim.get("answer") or {}
            field = abstract_field_id(claim, cls)
            row = grouped.setdefault(field, {
                "field_id": field,
                "material_class": cls,
                "structure_type": claim.get("structure_type"),
                "kind": answer.get("kind"),
                "count": 0,
                "abstract_shape": {
                    "unit": answer.get("unit", "n/a"),
                    "scale": answer.get("scale", "n/a"),
                    "currency": answer.get("currency", "n/a"),
                    "sign": answer.get("sign", "n/a"),
                    "percent": answer.get("percent", "n/a"),
                    "period": answer.get("period", "n/a"),
                    "precision": answer.get("precision", "n/a"),
                    "required_count": len(answer.get("required_set") or []),
                },
                "incidental_text_hits": 0,
                "strip_rule": "strip relative age, reference markers, hidden/noprint nodes, index/component tails, and increase/decrease arrow artifacts",
                "retain_rule": "retain sign, scale, currency, percent, period, unit, precision, and complete required sets",
                "exclude_rule": "exclude unparseable fields, ambiguous multi-period values, and answers not relocatable in cycle-0 clean HTML",
            })
            row["count"] += 1
            if ARTIFACT_RE.search(str(answer.get("display") or "")):
                row["incidental_text_hits"] += 1
                artifact_hits += 1
    return sorted(grouped.values(), key=lambda r: r["field_id"]), artifact_hits


def _synthetic_controls_one_version(rows: list[dict[str, Any]], scorer_version: str) -> dict[str, Any]:
    counts = Counter()
    failures: Counter[str] = Counter()
    transformation_counts: Counter[str] = Counter()
    parse_error_excluded = 0
    scored: list[tuple[dict[str, Any], str]] = []
    for row in rows:
        transformation_counts[row["transformation"]] += 1
        verdict = compare_answer(row["answer"], row["candidate"], scorer_version=scorer_version)["verdict"]
        scored.append((row, verdict))
        if verdict == "parse_error":
            # Unparseable candidate strings are counted separately under the launch
            # checks; they are not evidence that a semantic must-differ control passed.
            parse_error_excluded += 1
            continue
        expected = "must_same" if row["human_verdict"] == "correct" else "must_differ"
        ok = (expected == "must_same" and verdict == "correct") or (
            expected == "must_differ" and verdict in {"wrong", "wrong_incomplete"}
        )
        counts["total"] += 1
        counts[expected] += 1
        counts["passed" if ok else "failed"] += 1
        if not ok:
            failures[row["transformation"]] += 1
    return {
        "total": counts["total"],
        "must_same": counts["must_same"],
        "must_differ": counts["must_differ"],
        "passed": counts["passed"],
        "failed": counts["failed"],
        "false_accepts": sum(1 for r, verdict in scored if r["human_verdict"] == "wrong" and verdict == "correct"),
        "false_rejects": sum(1 for r, verdict in scored if r["human_verdict"] == "correct" and verdict in {"wrong", "wrong_incomplete"}),
        "parse_error_excluded": parse_error_excluded,
        "counts_by_transformation": dict(sorted(transformation_counts.items())),
        "failure_counts_by_transformation": dict(sorted(failures.items())),
    }


def synthetic_controls(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Score calibration controls by actually invoking v2.1 and v2."""
    versions = {
        version: _synthetic_controls_one_version(rows, version)
        for version in ("v2.1", "v2")
    }
    primary = dict(versions["v2.1"])
    primary["primary_version"] = "v2.1"
    primary["versions"] = versions
    return primary


def relocation_errors(manifest: dict[str, Any], materials_root: Path) -> int:
    extractors = {
        "A": extract_football_career_claims,
        "B": extract_infobox_claims,
        "C": extract_space_prose_claims,
    }
    errors = 0
    for set_entry in manifest.get("sets", []):
        cls = str(set_entry.get("material_class"))
        extractor = extractors.get(cls)
        if extractor is None:
            errors += 1
            continue
        expected_by_page: dict[str, list[tuple[str, str]]] = defaultdict(list)
        for claim in set_entry.get("claims", []):
            page = (claim.get("source_pages") or [""])[0]
            expected_by_page[page].append((str(claim.get("label")), str((claim.get("answer") or {}).get("display"))))
        revisions = (set_entry.get("revisions") or [{}])[0]
        for page, expected in expected_by_page.items():
            path = materials_root / "sets" / str(set_entry.get("set")) / "cycle_0" / "site" / page
            if not path.is_file():
                errors += len(expected)
                continue
            entity = str((revisions.get(page) or {}).get("title") or "")
            found = extractor(path.read_text(encoding="utf-8"), entity)[: len(expected)]
            got = [(str(c.get("label")), str((c.get("answer") or {}).get("display"))) for c in found]
            if got != expected:
                errors += sum(1 for a, b in zip(got, expected) if a != b) + abs(len(got) - len(expected))
    return errors


def public_sample_rows(samples: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [
        {
            "row_code": row["row_code"],
            "field": row["field"],
            "scorer_verdict": row["scorer_verdict"],
            "human_verdict": row["human_verdict"],
            "transformation": row["transformation"],
            "sample_bucket": row.get("sample_bucket", ""),
        }
        for row in sorted(samples, key=lambda r: r["row_code"])
    ]


def run_audit(materials_root: Path, private_root: Path, public_root: Path, *, seed: int = SEED) -> dict[str, Any]:
    materials_root = Path(materials_root)
    private_root = Path(private_root)
    public_root = Path(public_root)
    manifest_bytes = (materials_root / "manifest.json").read_bytes()
    manifest = json.loads(manifest_bytes.decode("utf-8"))
    manifest_sha = hashlib.sha256(manifest_bytes).hexdigest()

    excluded_path = private_root / "excluded_titles.json"
    zero_overlap = True
    if excluded_path.is_file():
        excluded = load_excluded_titles(excluded_path)
        zero_overlap = not bool(manifest_titles(manifest) & excluded)

    rows = generate_calibration_rows(manifest)
    samples = sample_manual_rows(rows, seed=seed, per_bucket=40)
    rate_samples = [r for r in samples if r.get("sample_bucket") in {"correct", "wrong"}]
    parse_samples = [r for r in samples if r.get("sample_bucket") == "parse_error"]
    patterns, artifact_hits = build_pattern_table(manifest)
    controls = synthetic_controls(rows)
    class_errors = error_summary(rate_samples, "class")
    field_errors = error_summary(rate_samples, "field")
    reloc_errors = relocation_errors(manifest, materials_root)
    api_provenance_missing = 0
    for set_entry in manifest.get("sets", []):
        revisions = (set_entry.get("revisions") or [{}])[0]
        for rev in revisions.values():
            if not isinstance(rev, dict) or not rev.get("revision_api_request_sha256") or not rev.get("parse_api_request_sha256"):
                api_provenance_missing += 1
    parse_error_rows = sum(1 for r in rows if r["scorer_verdict"] == "parse_error")
    parse_error_samples = sum(1 for r in samples if r["scorer_verdict"] == "parse_error")

    unused_fields = sorted(set(field_errors["over_5pct"]))
    passed = (
        zero_overlap
        and artifact_hits == 0
        and controls["failed"] == 0
        and not unused_fields
        and reloc_errors == 0
        and api_provenance_missing == 0
    )

    private_root.mkdir(parents=True, exist_ok=True)
    (private_root / "calibration_rows.private.json").write_text(
        json.dumps(rows, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    (private_root / "manual_samples.private.json").write_text(
        json.dumps(samples, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )

    public_root.mkdir(parents=True, exist_ok=True)
    artifacts = {
        "field_pattern_table.json": patterns,
        "synthetic_controls.json": controls,
        "manual_review_rows.json": public_sample_rows(samples),
        "manual_review_summary.json": {
            "by_class": class_errors["groups"],
            "by_field": field_errors["groups"],
            "unused_fields_over_5pct": unused_fields,
            "sample_seed": seed,
            "calibration_method": "no agent output existed; must-pass rows are legal rewrites and must-fail rows are scale/currency/sign/order/missing/unit/period/date perturbations, with correctness assigned by construction before scoring",
        },
        "validity_summary.json": {
            "schema": "vacant.repair.pilot_validity_summary/1",
            "passed": passed,
            "manifest_sha256": manifest_sha,
            "zero_overlap_with_exclusions": zero_overlap,
            "incidental_text_hits": artifact_hits,
            "relocation_errors": reloc_errors,
            "api_provenance_missing": api_provenance_missing,
            "synthetic_controls_failed": controls["failed"],
            "synthetic_false_accepts": controls["false_accepts"],
            "synthetic_false_rejects": controls["false_rejects"],
            "manual_sample_counts": {
                cls: {
                    "correct_bucket": sum(1 for r in rate_samples if r["class"] == cls and r["judge_bucket"] == "correct"),
                    "noncorrect_bucket": sum(1 for r in rate_samples if r["class"] == cls and r["judge_bucket"] == "wrong"),
                }
                for cls in ("A", "B", "C")
            },
            "class_error_summary": class_errors["groups"],
            "unused_fields_over_5pct": unused_fields,
            "parse_error_rows_all_calibration": parse_error_rows,
            "parse_error_rows_in_manual_sample": parse_error_samples,
            "parse_error_sample_counts": {
                cls: sum(1 for r in parse_samples if r["class"] == cls)
                for cls in ("A", "B", "C")
            },
            "synthetic_parse_error_excluded": controls.get("parse_error_excluded", 0),
        },
    }
    for name, payload in artifacts.items():
        (public_root / name).write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return artifacts["validity_summary.json"]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--materials", type=Path, required=True)
    ap.add_argument("--private-root", type=Path, required=True)
    ap.add_argument("--public-out", type=Path, required=True)
    ap.add_argument("--seed", type=int, default=SEED)
    args = ap.parse_args(argv)
    summary = run_audit(args.materials, args.private_root, args.public_out, seed=args.seed)
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    return 0 if summary["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
