"""Closed-equivalence answer scorer v2 for repair materials.

The accepted surface forms are frozen in ops/redo/review/SCORER_V2_RULES_20261129.md.
Anything outside that list is parse_error; parsed omissions are wrong_incomplete.
"""

from __future__ import annotations

import re
from decimal import Decimal
from typing import Any

try:
    from .generator import (
        MONTH_RE,
        SCALE_FACTORS,
        SCALE_RE,
        SCALE_WORDS,
        UNIT_ALTERNATION,
        canonical_decimal_text,
        canonical_unit,
        normalize_ws,
        parse_count_answer,
        parse_money_answer,
        parse_date_answer,
        strip_incidental_text,
    )
except ImportError:  # direct script execution
    from generator import (  # type: ignore
        MONTH_RE,
        SCALE_FACTORS,
        SCALE_RE,
        SCALE_WORDS,
        UNIT_ALTERNATION,
        canonical_decimal_text,
        canonical_unit,
        normalize_ws,
        parse_count_answer,
        parse_money_answer,
        parse_date_answer,
        strip_incidental_text,
    )

CORRECT = "correct"
WRONG = "wrong"
WRONG_INCOMPLETE = "wrong_incomplete"
PARSE_ERROR = "parse_error"

_COMPONENT_ARTIFACT_RE = re.compile(
    r"\s*[;,]\s*[^;,()]*\b(?:index\s+)?components?\b(?:\s*\([^()]*\))?",
    flags=re.I,
)


def strip_answer_artifacts(text: str) -> str:
    out = strip_incidental_text(text)
    previous = None
    while previous != out:
        previous = out
        out = _COMPONENT_ARTIFACT_RE.sub("", out)
    return normalize_ws(out)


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


def _result(verdict: str, mismatches: list[str] | None = None, missing: list[str] | None = None, rule: str = "") -> dict[str, Any]:
    return {
        "verdict": verdict,
        "mismatches": sorted(set(mismatches or [])),
        "missing": sorted(set(missing or [])),
        "incomplete": verdict == WRONG_INCOMPLETE,
        "rule": rule,
    }


def _finish(mismatches: list[str], missing: list[str], rule: str) -> dict[str, Any]:
    wrong_dims = [x for x in mismatches if x not in set(missing)]
    if wrong_dims:
        return _result(WRONG, mismatches, missing, rule)
    if missing:
        return _result(WRONG_INCOMPLETE, mismatches, missing, rule)
    return _result(CORRECT, mismatches, missing, rule)


def _parse_error(reason: str, rule: str) -> dict[str, Any]:
    return _result(PARSE_ERROR, [reason], [], rule)


_PAIR_APPS_ATOM_RE = r"(?:\*\*(\d+)\*\*|(\d+))"
_PAIR_GOALS_ATOM_RE = r"(?:\*\*\((\d+)\)\*\*|\((\d+)\))"
_PAIR_FULL_V2_RE = re.compile(
    rf"{_PAIR_APPS_ATOM_RE}\s*(?:and\s*)?{_PAIR_GOALS_ATOM_RE}",
    flags=re.I,
)
_PAIR_FULL_V21_RE = re.compile(
    rf"{_PAIR_APPS_ATOM_RE}(?:\s*,\s*|\s*and\s*|\s*){_PAIR_GOALS_ATOM_RE}",
    flags=re.I,
)
_PAIR_GOALS_ONLY_RE = re.compile(_PAIR_GOALS_ATOM_RE, flags=re.I)
_PAIR_APPS_ONLY_V2_RE = re.compile(_PAIR_APPS_ATOM_RE, flags=re.I)
_PAIR_APPS_ONLY_V21_RE = re.compile(rf"{_PAIR_APPS_ATOM_RE}\s*,?", flags=re.I)


def _atom_int(match: re.Match[str], first_group: int) -> int:
    value = match.group(first_group) or match.group(first_group + 1)
    if value is None:
        raise ValueError("integer-pair atom regex did not capture a number")
    return int(value)


def _strip_outer_bold_once(text: str) -> str:
    """Strip one bold pair only when it wraps the entire candidate.

    Component-level bold is handled directly by the closed integer-pair grammar.
    This deliberately does not implement general Markdown emphasis stripping:
    spans that cut through a number/parenthesized component or wrap only the
    separator text must remain parse errors under E2.
    """
    if len(text) >= 4 and text.startswith("**") and text.endswith("**") and text.count("**") == 2:
        return text[2:-2]
    return text


def compare_integer_pair(expected: dict[str, Any], candidate: str, *, scorer_version: str = "v2") -> dict[str, Any]:
    rule = "E1/E2 integer_pair" if scorer_version == "v2" else "E1/E2/E14 integer_pair"
    cleaned = normalize_ws(strip_answer_artifacts(candidate))
    cleaned = normalize_ws(_strip_outer_bold_once(cleaned))

    full_re = _PAIR_FULL_V21_RE if scorer_version == "v2.1" else _PAIR_FULL_V2_RE
    missing: list[str] = []
    m = full_re.fullmatch(cleaned)
    if m:
        got_apps = _atom_int(m, 1)
        got_goals = _atom_int(m, 3)
    else:
        mg = _PAIR_GOALS_ONLY_RE.fullmatch(cleaned)
        apps_re = _PAIR_APPS_ONLY_V21_RE if scorer_version == "v2.1" else _PAIR_APPS_ONLY_V2_RE
        ma = apps_re.fullmatch(cleaned)
        if mg:
            got_apps = None
            got_goals = _atom_int(mg, 1)
            missing.append("apps")
        elif ma:
            got_apps = _atom_int(ma, 1)
            got_goals = None
            missing.append("goals")
        else:
            return _parse_error("integer_pair_syntax", rule)

    mismatches: list[str] = []
    if got_apps is not None and got_apps != int(expected.get("apps")):
        mismatches.append("apps")
    if got_goals is not None and got_goals != int(expected.get("goals")):
        mismatches.append("goals")
    mismatches.extend(x for x in missing if x not in mismatches)
    return _finish(mismatches, missing, rule)


def compare_money(expected: dict[str, Any], candidate: str) -> dict[str, Any]:
    rule = "E3/E4/E5 money"
    cleaned = strip_answer_artifacts(candidate)
    cleaned = re.sub(r"^US-(?=\d)", "US$-", cleaned)
    parsed = parse_money_answer(cleaned, require_currency=False)
    if parsed is None:
        return _parse_error("money_syntax", rule)
    got = parsed["components"]
    mismatches: list[str] = []
    missing: list[str] = []
    if _scaled_value(got) != _scaled_value(expected):
        mismatches.append("amount_scale")
    if str(got.get("currency") or "") != str(expected.get("currency") or ""):
        mismatches.append("currency")
        if not got.get("currency"):
            missing.append("currency")
    if str(got.get("sign") or "") != str(expected.get("sign") or ""):
        mismatches.append("sign")
    if bool(got.get("percent")) != bool(expected.get("percent")):
        mismatches.append("percent")
    if _norm_period(got.get("period")) != _norm_period(expected.get("period")):
        mismatches.append("period")
        if expected.get("period") and not got.get("period"):
            missing.append("period")
    return _finish(mismatches, missing, rule)


_GRANULARITY_ORDER = {"year": 0, "month": 1, "day": 2}
_DATE_BODY_RE = (
    rf"(?:\d{{4}}-\d{{2}}-\d{{2}}|\d{{4}}-\d{{2}}|\d{{4}}|"
    rf"\d{{1,2}}\s+(?:{MONTH_RE})\s+\d{{4}}|"
    rf"(?:{MONTH_RE})\s+\d{{1,2}},?\s+\d{{4}}|"
    rf"(?:{MONTH_RE})\s+\d{{4}})"
)
_TIME_RE = r"\d{1,2}:\d{2}(?::\d{2})?"
_ZONE_RE = r"(?:UT|UTC)"
_PAREN_TIME_ZONE_RE = rf"\(\s*{_TIME_RE}\s+[A-Z]{{2,5}}\s*\)"
_PAREN_DATE_ZONE_RE = rf"\(\s*(?:{MONTH_RE})\s+\d{{1,2}}\s+[A-Z]{{2,5}}\s*\)"
_DATE_SUFFIX_RE = (
    rf"(?:(?:\s*,\s*|\s+)(?:at\s+)?{_TIME_RE}\s*{_ZONE_RE}|\s+{_ZONE_RE})"
    rf"(?:\s*(?:{_PAREN_TIME_ZONE_RE}|{_PAREN_DATE_ZONE_RE}))?"
)
_DATE_FULL_RE = re.compile(rf"({_DATE_BODY_RE})({_DATE_SUFFIX_RE})?", flags=re.I)


def compare_date(expected: dict[str, Any], candidate: str) -> dict[str, Any]:
    rule = "E6/E7 date"
    cleaned = strip_answer_artifacts(candidate)
    m = _DATE_FULL_RE.fullmatch(cleaned)
    if not m:
        return _parse_error("date_syntax", rule)
    parsed = parse_date_answer(m.group(1))
    if parsed is None:
        return _parse_error("date_syntax", rule)
    got = parsed["components"]

    mismatches: list[str] = []
    missing: list[str] = []
    got_gran = str(got.get("granularity") or "")
    exp_gran = str(expected.get("granularity") or "")
    if got_gran != exp_gran:
        mismatches.append("precision")
        if _GRANULARITY_ORDER.get(got_gran, 99) < _GRANULARITY_ORDER.get(exp_gran, -1):
            missing.append("precision")
    for dim in ("year", "month", "day"):
        if dim in expected and dim in got and got.get(dim) != expected.get(dim):
            mismatches.append(dim)
    return _finish(mismatches, missing, rule)


_ISIN_RE = re.compile(r"[A-Z]{2}[A-Z0-9]{9}[0-9]")
_LISTING_RE = re.compile(
    r"([A-Za-z][A-Za-z0-9 .&_-]{0,40}?)\s*:\s*([A-Za-z0-9][A-Za-z0-9.-]{0,15})(?:\s*\(\s*Class\s+[AB]\s*\))?",
    flags=re.I,
)
_TICKER_ONLY_RE = re.compile(r"([A-Za-z0-9][A-Za-z0-9.-]{0,15})(?:\s*\(\s*Class\s+[AB]\s*\))?", flags=re.I)


def _parse_identifier_candidate(candidate: str) -> dict[str, Any] | None:
    cleaned = strip_answer_artifacts(candidate)
    if not cleaned:
        return None
    isin_parts = re.split(r"\s*[;,/]\s*", cleaned)
    if isin_parts and all(_ISIN_RE.fullmatch(part.upper()) for part in isin_parts):
        seen: list[str] = []
        for part in isin_parts:
            code = part.upper()
            if code not in seen:
                seen.append(code)
        return {"isins": seen}

    parts = re.split(r"\s*[;,]\s*", cleaned)
    listings: list[dict[str, str | None]] = []
    for part in parts:
        part = normalize_ws(part)
        if not part:
            return None
        m = _LISTING_RE.fullmatch(part)
        if m:
            item = {"exchange": normalize_ws(m.group(1)).upper(), "ticker": m.group(2).upper()}
        else:
            mt = _TICKER_ONLY_RE.fullmatch(part)
            if not mt:
                return None
            item = {"exchange": None, "ticker": mt.group(1).upper()}
        if item not in listings:
            listings.append(item)
    if not listings:
        return None
    return {"listings": listings}


def compare_identifier_set(expected: dict[str, Any], candidate: str) -> dict[str, Any]:
    rule = "E8/E9 identifier_set"
    parsed = _parse_identifier_candidate(candidate)
    if parsed is None:
        return _parse_error("identifier_syntax", rule)

    if "isins" in expected:
        got_set = set(parsed.get("isins") or [])
        exp_set = set(expected.get("isins") or [])
        if not got_set:
            return _parse_error("identifier_syntax", rule)
        extra = got_set - exp_set
        missing_set = exp_set - got_set
        mismatches = ["required_set"] if extra or missing_set else []
        missing = ["required_set"] if not extra and missing_set else []
        return _finish(mismatches, missing, rule)

    got_items = list(parsed.get("listings") or [])
    exp_items = list(expected.get("listings") or [])
    exp_pairs = {(str(x.get("exchange") or "").upper(), str(x.get("ticker") or "").upper()) for x in exp_items}
    exp_tickers = {ticker for _, ticker in exp_pairs}
    got_pairs: set[tuple[str, str]] = set()
    incorrect = False
    incomplete = False

    for item in got_items:
        exchange = item.get("exchange")
        ticker = str(item.get("ticker") or "").upper()
        if exchange is None:
            if ticker in exp_tickers:
                incomplete = True
            else:
                incorrect = True
            continue
        pair = (str(exchange).upper(), ticker)
        got_pairs.add(pair)
        if pair not in exp_pairs:
            incorrect = True

    missing_pairs = exp_pairs - got_pairs
    if missing_pairs:
        incomplete = True
    mismatches = ["required_set"] if incorrect or incomplete else []
    missing = ["required_set"] if incomplete and not incorrect else []
    return _finish(mismatches, missing, rule)


def compare_count(expected: dict[str, Any], candidate: str) -> dict[str, Any]:
    rule = "E10 count"
    cleaned = strip_answer_artifacts(candidate)
    parsed = parse_count_answer(cleaned, unit=str(expected.get("unit") or "count"))
    if parsed is None:
        return _parse_error("count_syntax", rule)
    got = parsed["components"]
    mismatches: list[str] = []
    missing: list[str] = []
    if _scaled_value(got) != _scaled_value(expected):
        mismatches.append("amount_scale")
    if str(got.get("sign") or "") != str(expected.get("sign") or ""):
        mismatches.append("sign")
    if _norm_period(got.get("period")) != _norm_period(expected.get("period")):
        mismatches.append("period")
        if expected.get("period") and not got.get("period"):
            missing.append("period")
    return _finish(mismatches, missing, rule)


def _unit_pattern() -> str:
    units = set(UNIT_ALTERNATION.split("|")) | {"cm/s"}
    return "|".join(re.escape(u) for u in sorted(units, key=len, reverse=True))


_PRIMARY_UNIT_RE = _unit_pattern()
_CONVERSION_UNIT_RE = _PRIMARY_UNIT_RE + r"|in/s|lb"
_NUMBER_RE = r"\d[\d,]*(?:\.\d+)?"
_QUANTITY_CORE_RE = re.compile(
    rf"([+-]?)({_NUMBER_RE})(?:\s+({SCALE_RE}))?(\s+|-)({_PRIMARY_UNIT_RE})",
    flags=re.I,
)
_BARE_QUANTITY_RE = re.compile(rf"([+-]?)({_NUMBER_RE})(?:\s+({SCALE_RE}))?", flags=re.I)
_CONVERSION_RE = re.compile(rf"({_NUMBER_RE})\s+({_CONVERSION_UNIT_RE})", flags=re.I)

_LENGTH_FACTORS = {
    "m": 1.0,
    "km": 1000.0,
    "mile": 1609.344,
    "ft": 0.3048,
}
_MASS_FACTORS = {
    "kg": 1.0,
    "tonne": 1000.0,
    "ton": 907.18474,
    "lb": 0.45359237,
}
_SPEED_FACTORS = {
    "m/s": 1.0,
    "km/s": 1000.0,
    "km/h": 1000.0 / 3600.0,
    "cm/s": 0.01,
    "in/s": 0.0254,
    "mile/s": 1609.344,
    "mi/s": 1609.344,
    "mph": 0.44704,
}


def _conversion_dimension(unit: str) -> tuple[str, float] | None:
    low = canonical_unit(unit).lower()
    if low in _LENGTH_FACTORS:
        return "length", _LENGTH_FACTORS[low]
    if low in _MASS_FACTORS:
        return "mass", _MASS_FACTORS[low]
    if low in _SPEED_FACTORS:
        return "speed", _SPEED_FACTORS[low]
    if unit.lower() == "mi/s":
        return "speed", _SPEED_FACTORS["mi/s"]
    return None


def _conversion_matches(primary_amount: str, primary_unit: str, conv_amount: str, conv_unit: str) -> bool | None:
    p = _conversion_dimension(primary_unit)
    c = _conversion_dimension(conv_unit)
    if p is None or c is None or p[0] != c[0]:
        return False
    pa = _decimal(primary_amount)
    ca = _decimal(conv_amount)
    if pa is None or ca is None:
        return None
    primary_base = float(pa) * p[1]
    conv_base = float(ca) * c[1]
    if primary_base == 0 or conv_base == 0:
        return primary_base == conv_base
    return abs(primary_base - conv_base) / max(abs(primary_base), abs(conv_base)) <= 0.01


def _split_quantity_parenthetical(cleaned: str) -> tuple[str, str | None, tuple[str, str] | None, bool]:
    m = re.search(r"\s*\(([^()]*)\)\s*$", cleaned)
    if not m:
        return cleaned, None, None, False
    inner = normalize_ws(m.group(1))
    core = normalize_ws(cleaned[: m.start()])
    cm = _CONVERSION_RE.fullmatch(inner)
    if cm:
        conv_amount = canonical_decimal_text(cm.group(1))
        conv_unit = canonical_unit(cm.group(2))
        return core, None, (conv_amount, conv_unit), False
    if re.search(r"\d", inner):
        return core, inner, None, False
    return cleaned, None, None, True


def compare_quantity(expected: dict[str, Any], candidate: str) -> dict[str, Any]:
    rule = "E11/E12/E13 quantity"
    cleaned = strip_answer_artifacts(candidate)
    if cleaned.lower().startswith("about "):
        cleaned = normalize_ws(cleaned[6:])
    core, period, conversion, bad_parenthetical = _split_quantity_parenthetical(cleaned)
    if bad_parenthetical:
        return _parse_error("quantity_syntax", rule)

    m = _QUANTITY_CORE_RE.fullmatch(core)
    missing: list[str] = []
    mismatches: list[str] = []
    conversion_mismatch = False
    if m:
        sign = "negative" if m.group(1) == "-" else "positive"
        amount = canonical_decimal_text(m.group(2))
        scale = SCALE_WORDS.get((m.group(3) or "").lower(), "") if m.group(3) else ""
        separator = m.group(4)
        unit_raw = m.group(5)
        if separator == "-" and unit_raw.lower().endswith("s") and "/" not in unit_raw:
            return _parse_error("quantity_hyphen_unit", rule)
        unit = "%" if unit_raw in {"%", "percent"} else canonical_unit(unit_raw)
        got = {
            "amount": amount,
            "scale": scale,
            "unit": unit,
            "sign": sign,
            "percent": unit == "%",
        }
        if conversion is not None:
            conv_amount, conv_unit = conversion
            if _conversion_matches(amount, unit, conv_amount, conv_unit) is not True:
                conversion_mismatch = True
    else:
        bm = _BARE_QUANTITY_RE.fullmatch(core)
        if not bm:
            return _parse_error("quantity_syntax", rule)
        amount = canonical_decimal_text(bm.group(2))
        scale = SCALE_WORDS.get((bm.group(3) or "").lower(), "") if bm.group(3) else ""
        bare_sign = "negative" if bm.group(1) == "-" else "positive"
        got = {"amount": amount, "scale": scale, "unit": "", "sign": bare_sign, "percent": False}
        missing.append("unit")
        conversion_mismatch = conversion is not None

    if period:
        got["period"] = period

    if _scaled_value(got) != _scaled_value(expected):
        mismatches.append("amount_scale")
    if got.get("unit"):
        if str(got.get("unit") or "").lower() != str(expected.get("unit") or "").lower():
            mismatches.append("unit")
    else:
        mismatches.append("unit")
    if str(got.get("sign") or "") != str(expected.get("sign") or ""):
        mismatches.append("sign")
    if bool(got.get("percent")) != bool(expected.get("percent")):
        mismatches.append("percent")
    if _norm_period(got.get("period")) != _norm_period(expected.get("period")):
        mismatches.append("period")
        if expected.get("period") and not got.get("period"):
            missing.append("period")
    if conversion_mismatch:
        mismatches.append("conversion")
    return _finish(mismatches, missing, rule)


def compare_answer_v2(answer: dict[str, Any], candidate: str, *, scorer_version: str = "v2") -> dict[str, Any]:
    if scorer_version not in {"v2", "v2.1"}:
        raise ValueError(f"unknown scorer_version: {scorer_version!r}")
    candidate = candidate.strip()
    if not candidate:
        return _parse_error("empty", "common")
    kind = answer.get("kind")
    expected = answer.get("components") or {}
    if kind == "integer_pair":
        return compare_integer_pair(expected, candidate, scorer_version=scorer_version)
    if kind == "money":
        return compare_money(expected, candidate)
    if kind == "date":
        return compare_date(expected, candidate)
    if kind == "identifier_set":
        return compare_identifier_set(expected, candidate)
    if kind == "count":
        return compare_count(expected, candidate)
    if kind == "quantity":
        return compare_quantity(expected, candidate)
    return _parse_error("unknown_answer_kind", "common")


def compare_answer_v21(answer: dict[str, Any], candidate: str) -> dict[str, Any]:
    return compare_answer_v2(answer, candidate, scorer_version="v2.1")


compare_answer = compare_answer_v2

__all__ = [
    "CORRECT",
    "WRONG",
    "WRONG_INCOMPLETE",
    "PARSE_ERROR",
    "compare_answer",
    "compare_answer_v2",
    "compare_answer_v21",
    "strip_answer_artifacts",
]
