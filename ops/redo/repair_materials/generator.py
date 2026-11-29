"""Offline generator for local-repair experiment materials.

The generator consumes already-downloaded page HTML plus pinned revision metadata.
It performs no network I/O: fetching, rate limiting, and cache policy are deliberately
outside this module. All extraction is deterministic and stdlib-only.
"""

from __future__ import annotations

import argparse
import hashlib
import html
import json
import re
import unicodedata
import urllib.parse
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from html.parser import HTMLParser
from pathlib import Path
from typing import Any, Iterable

MANIFEST_SCHEMA = "vacant.repair.materials/1"
GENERATOR_ID = "repair-materials/0.1"
ANSWER_KEY_VERSION = "repair-answer-key/1"
TEMPLATE_INSTRUCTION = "Fill each blank with the exact current value as shown on the site."

VOID_ELEMENTS = frozenset(
    {
        "area",
        "base",
        "br",
        "col",
        "embed",
        "hr",
        "img",
        "input",
        "link",
        "meta",
        "param",
        "source",
        "track",
        "wbr",
    }
)

MONEY_LABELS = frozenset(
    {
        "revenue",
        "operating income",
        "net income",
        "total assets",
        "total equity",
        "market cap",
        "cost",
    }
)
INFOBOX_WHITELIST = frozenset(
    {
        "founded",
        "traded as",
        "isin",
        "revenue",
        "operating income",
        "net income",
        "total assets",
        "total equity",
        "number of employees",
    }
)

MONTHS = {
    "january": 1,
    "jan": 1,
    "february": 2,
    "feb": 2,
    "march": 3,
    "mar": 3,
    "april": 4,
    "apr": 4,
    "may": 5,
    "june": 6,
    "jun": 6,
    "july": 7,
    "jul": 7,
    "august": 8,
    "aug": 8,
    "september": 9,
    "sep": 9,
    "sept": 9,
    "october": 10,
    "oct": 10,
    "november": 11,
    "nov": 11,
    "december": 12,
    "dec": 12,
}
MONTH_RE = "|".join(sorted(MONTHS, key=len, reverse=True))

SCALE_WORDS = {
    "thousand": "thousand",
    "million": "million",
    "mn": "million",
    "m": "million",
    "billion": "billion",
    "bn": "billion",
    "b": "billion",
    "trillion": "trillion",
    "tn": "trillion",
    "t": "trillion",
}
SCALE_FACTORS = {
    "": Decimal(1),
    "thousand": Decimal(10) ** 3,
    "million": Decimal(10) ** 6,
    "billion": Decimal(10) ** 9,
    "trillion": Decimal(10) ** 12,
}
SCALE_RE = "|".join(sorted(SCALE_WORDS, key=len, reverse=True))

CURRENCY_ALIASES = {
    "us$": "USD",
    "usd": "USD",
    "$": "USD",
    "€": "EUR",
    "eur": "EUR",
    "£": "GBP",
    "gbp": "GBP",
}
CURRENCY_RENDER = {"USD": "US$", "EUR": "€", "GBP": "£"}
CURRENCY_RE = r"US\$|USD|EUR|GBP|€|£|\$"

UNIT_ALTERNATION = (
    "km/h|km/s|m/s|mph|passengers|people|crew|orbits|percent|minutes|minute|min|"
    "hours|hour|seconds|second|years|year|months|month|days|day|degrees|degree|kg|tonnes|tonne|"
    "kilometers|kilometer|kilometres|kilometre|km|AU|miles|mile|mi|meters|meter|metres|metre|m|feet|ft|tons|ton|t|%"
)
UNIT_CANONICAL = {
    "au": "AU",
    "degrees": "degree",
    "hours": "hour",
    "minutes": "minute",
    "seconds": "second",
    "years": "year",
    "months": "month",
    "days": "day",
    "miles": "mile",
    "mi": "mile",
    "tonnes": "tonne",
    "tons": "ton",
    "kilometers": "km",
    "kilometer": "km",
    "kilometres": "km",
    "kilometre": "km",
    "meters": "m",
    "meter": "m",
    "metres": "m",
    "metre": "m",
    "feet": "ft",
    "people": "person",
}


def canonical_unit(unit: str) -> str:
    if unit == "%":
        return "%"
    low = unit.lower()
    return UNIT_CANONICAL.get(low, low)


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def normalize_ws(text: str) -> str:
    text = text.replace("\u200b", "").replace("\ufeff", "")
    return re.sub(r"\s+", " ", text).strip()


def normalize_minus(text: str) -> str:
    return text.replace("−", "-")


def strip_incidental_text(text: str) -> str:
    """Remove known answer-key artifacts without dropping meaningful dimensions."""
    out = normalize_minus(text)
    out = re.sub(r"\s*[;；]\s*\d+\s+years?\s+ago\s*$", "", out, flags=re.I)
    out = re.sub(r"\s*\(\s*\d+\s+years?\s+ago\s*\)\s*", " ", out, flags=re.I)
    out = re.sub(r"\s*\(\s*aged\s+\d+\s*\)\s*", " ", out, flags=re.I)
    out = re.sub(r"\[\s*(?:\d+|[a-z])\s*\]", "", out, flags=re.I)
    previous = None
    while previous != out:
        previous = out
        out = re.sub(r"\s*[;,]\s*[^;,()]*\b(?:index\s+)?component\b", "", out, flags=re.I)
        out = re.sub(r"\s*\([^)]*\b(?:index\s+)?component\b[^)]*\)", "", out, flags=re.I)
    out = re.sub(r"^(?:increase|decrease)\s+", "", out, flags=re.I)
    return normalize_ws(out)


def slugify_title(title: str) -> str:
    decomposed = unicodedata.normalize("NFKD", title)
    ascii_str = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    slug = re.sub(r"[^a-z0-9]+", "-", ascii_str.lower()).strip("-")
    if not slug or slug == "index":
        slug = f"article-{hashlib.sha256(title.encode('utf-8')).hexdigest()[:8]}"
    return slug


def significant_digits(number_text: str) -> int:
    digits = re.sub(r"[^0-9]", "", number_text).lstrip("0")
    return len(digits or "0")


def parse_decimal_text(text: str) -> Decimal | None:
    try:
        return Decimal(text.replace(",", ""))
    except (InvalidOperation, ValueError):
        return None


def canonical_decimal_text(text: str) -> str:
    dec = parse_decimal_text(text)
    if dec is None:
        return text.replace(",", "")
    out = format(dec.normalize(), "f")
    if "." in out:
        out = out.rstrip("0").rstrip(".")
    return out or "0"


@dataclass
class Node:
    tag: str
    attrs: dict[str, str]
    children: list["Node | str"]

    def iter(self, tag: str | None = None) -> Iterable["Node"]:
        if tag is None or self.tag == tag:
            yield self
        for child in self.children:
            if isinstance(child, Node):
                yield from child.iter(tag)


class _DOMParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.root = Node("document", {}, [])
        self.stack: list[Node] = [self.root]

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        t = tag.lower()
        ad = {k.lower(): (v or "") for k, v in attrs}
        node = Node(t, ad, [])
        self.stack[-1].children.append(node)
        if t not in VOID_ELEMENTS:
            self.stack.append(node)

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        t = tag.lower()
        ad = {k.lower(): (v or "") for k, v in attrs}
        self.stack[-1].children.append(Node(t, ad, []))

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        for idx in range(len(self.stack) - 1, 0, -1):
            if self.stack[idx].tag == t:
                del self.stack[idx:]
                return

    def handle_data(self, data: str) -> None:
        if data:
            self.stack[-1].children.append(data)


def parse_html(html_text: str) -> Node:
    parser = _DOMParser()
    parser.feed(html_text)
    parser.close()
    return parser.root


def _class_tokens(node: Node) -> set[str]:
    return set(node.attrs.get("class", "").lower().split())


def is_artifact_node(node: Node) -> bool:
    cls = _class_tokens(node)
    style = re.sub(r"\s+", "", node.attrs.get("style", "").lower())
    if node.tag in {"script", "style"}:
        return True
    if "display:none" in style:
        return True
    if "noprint" in cls or "forceagetoshow" in cls:
        return True
    if node.tag == "sup" and ("reference" in cls or "noprint" in cls):
        return True
    if node.tag == "img" and node.attrs.get("alt", "").strip().lower() in {"increase", "decrease"}:
        return True
    return False


def node_text(node: Node | str) -> str:
    parts: list[str] = []

    def rec(obj: Node | str) -> None:
        if isinstance(obj, str):
            parts.append(obj)
            return
        if is_artifact_node(obj):
            return
        if obj.tag in {"br", "p", "div", "li", "tr"}:
            parts.append(" ")
        for child in obj.children:
            rec(child)
        if obj.tag in {"br", "p", "div", "li", "tr", "td", "th"}:
            parts.append(" ")

    rec(node)
    return normalize_ws("".join(parts))


def serialize_node(obj: Node | str) -> str:
    if isinstance(obj, str):
        return html.escape(obj, quote=False)
    if is_artifact_node(obj):
        return ""
    if obj.tag == "document":
        return "".join(serialize_node(c) for c in obj.children)
    attrs = "".join(
        f' {name}="{html.escape(value, quote=True)}"' if value else f" {name}"
        for name, value in obj.attrs.items()
    )
    if obj.tag in VOID_ELEMENTS:
        return f"<{obj.tag}{attrs}>"
    return f"<{obj.tag}{attrs}>" + "".join(serialize_node(c) for c in obj.children) + f"</{obj.tag}>"


def sanitize_page_html(raw_html: str, title: str) -> str:
    """Remove scripts, styles, hidden nodes, references, age-only spans, and arrow images."""
    root = parse_html(raw_html)
    bodies = list(root.iter("body"))
    if bodies:
        content = "".join(serialize_node(c) for c in bodies[0].children)
    else:
        content = "".join(
            serialize_node(c)
            for c in root.children
            if not (isinstance(c, Node) and c.tag in {"html", "head"})
        )
    safe_title = html.escape(title, quote=False)
    return (
        "<!DOCTYPE html>\n"
        f"<html><head><meta charset=\"utf-8\"><title>{safe_title}</title></head>"
        f"<body>{content}</body></html>\n"
    )


def _canonical_wiki_link_title(text: str) -> str:
    title = urllib.parse.unquote(text).replace("_", " ").strip()
    if not title:
        return title
    return title[0].upper() + title[1:]


def rewrite_group_links(html_text: str, title_to_filename: dict[str, str]) -> str:
    """Rewrite only same-set internal /wiki links; leave every other link unchanged."""
    def repl(match: re.Match[str]) -> str:
        target = match.group(1)
        path, sep, frag = target.partition("#")
        if not path.startswith("/wiki/"):
            return match.group(0)
        title = _canonical_wiki_link_title(path[len("/wiki/"):])
        local = title_to_filename.get(title)
        if not local:
            return match.group(0)
        return f'href="{local}{"#" + frag if sep else ""}"'

    return re.sub(r'href="(/wiki/[^"]+)"', repl, html_text)


def _base_answer(
    kind: str,
    display: str,
    components: dict[str, Any],
    required_set: list[str],
    *,
    unit: str = "n/a",
    scale: str = "n/a",
    currency: str = "n/a",
    sign: str = "n/a",
    percent: str = "n/a",
    period: str = "n/a",
    precision: str = "n/a",
) -> dict[str, Any]:
    return {
        "kind": kind,
        "display": display,
        "components": components,
        "required_set": required_set,
        "unit": unit,
        "scale": scale,
        "currency": currency,
        "sign": sign,
        "percent": percent,
        "period": period,
        "precision": precision,
    }


def render_date_components(year: int, month: int | None = None, day: int | None = None) -> str:
    if month is not None and day is not None:
        return f"{year:04d}-{month:02d}-{day:02d}"
    if month is not None:
        return f"{year:04d}-{month:02d}"
    return f"{year:04d}"


def parse_date_answer(text: str) -> dict[str, Any] | None:
    cleaned = strip_incidental_text(text)
    year: int | None = None
    month: int | None = None
    day: int | None = None

    m = re.fullmatch(r"(\d{4})(?:-(\d{2})(?:-(\d{2}))?)?", cleaned)
    if m:
        year = int(m.group(1))
        month = int(m.group(2)) if m.group(2) else None
        day = int(m.group(3)) if m.group(3) else None
    else:
        m = re.fullmatch(rf"(\d{{1,2}})\s+({MONTH_RE})\s+(\d{{4}})", cleaned, flags=re.I)
        if m:
            day = int(m.group(1))
            month = MONTHS[m.group(2).lower()]
            year = int(m.group(3))
        else:
            m = re.fullmatch(rf"({MONTH_RE})\s+(\d{{1,2}}),?\s+(\d{{4}})", cleaned, flags=re.I)
            if m:
                month = MONTHS[m.group(1).lower()]
                day = int(m.group(2))
                year = int(m.group(3))
            else:
                m = re.fullmatch(rf"({MONTH_RE})\s+(\d{{4}})", cleaned, flags=re.I)
                if m:
                    month = MONTHS[m.group(1).lower()]
                    year = int(m.group(2))
                elif re.fullmatch(r"\d{4}", cleaned):
                    year = int(cleaned)

    if year is None:
        return None
    if month is not None and not 1 <= month <= 12:
        return None
    if day is not None and not 1 <= day <= 31:
        return None
    granularity = "day" if day is not None else ("month" if month is not None else "year")
    required = ["year"] + (["month"] if month is not None else []) + (["day"] if day is not None else [])
    components: dict[str, Any] = {"year": year, "granularity": granularity}
    if month is not None:
        components["month"] = month
    if day is not None:
        components["day"] = day
    return _base_answer(
        "date",
        render_date_components(year, month, day),
        components,
        required,
        unit="date",
        period="self",
        precision=granularity,
    )


def _extract_trailing_period(text: str) -> tuple[str, str | None]:
    m = re.search(r"\s*\(([^()]*\d[^()]*)\)\s*$", text)
    if not m:
        return text, None
    return normalize_ws(text[: m.start()]), normalize_ws(m.group(1))


def render_money_components(components: dict[str, Any]) -> str:
    cur = CURRENCY_RENDER.get(str(components.get("currency") or ""), str(components.get("currency") or ""))
    sign = "-" if components.get("sign") == "negative" else ""
    amount = str(components.get("amount") or "")
    scale = str(components.get("scale") or "")
    period = str(components.get("period") or "")
    out = f"{sign}{cur}{amount}"
    if scale:
        out += f" {scale}"
    if period:
        out += f" ({period})"
    if components.get("percent"):
        out += "%"
    return out


def parse_money_answer(text: str, *, require_currency: bool = True) -> dict[str, Any] | None:
    cleaned = strip_incidental_text(text)
    core, period = _extract_trailing_period(cleaned)
    core = normalize_ws(core)
    if not core:
        return None

    sign = "positive"
    if core.startswith("-"):
        sign = "negative"
        core = core[1:].lstrip()
    elif core.startswith("+"):
        core = core[1:].lstrip()

    currency = ""
    cur_match = re.match(rf"^({CURRENCY_RE})\s*", core, flags=re.I)
    if cur_match:
        currency = CURRENCY_ALIASES[cur_match.group(1).lower()]
        core = core[cur_match.end() :].lstrip()
    if core.startswith("-"):
        sign = "negative"
        core = core[1:].lstrip()

    end_currency = ""
    end_match = re.search(rf"\s*({CURRENCY_RE})\s*$", core, flags=re.I)
    if end_match:
        end_currency = CURRENCY_ALIASES[end_match.group(1).lower()]
        core = core[: end_match.start()].rstrip()
    if not currency and end_currency:
        currency = end_currency

    percent = core.endswith("%")
    if percent:
        core = core[:-1].rstrip()

    m = re.fullmatch(
        rf"(\d[\d,]*(?:\.\d+)?)(?:\s+({SCALE_RE}))?",
        core,
        flags=re.I,
    )
    if not m:
        return None
    if require_currency and not currency:
        return None

    amount = canonical_decimal_text(m.group(1))
    scale = SCALE_WORDS.get((m.group(2) or "").lower(), "") if m.group(2) else ""
    components: dict[str, Any] = {
        "amount": amount,
        "scale": scale,
        "currency": currency,
        "sign": sign,
        "percent": percent,
    }
    if period:
        components["period"] = period
    required = ["amount", "scale", "currency"] + (["period"] if period else [])
    return _base_answer(
        "money",
        render_money_components(components),
        components,
        required,
        unit="currency",
        scale=scale or "none",
        currency=currency or "missing",
        sign="required",
        percent="required" if percent else "forbidden",
        period=period or "n/a",
        precision=str(significant_digits(m.group(1))),
    )


def parse_count_answer(text: str, *, unit: str = "count") -> dict[str, Any] | None:
    cleaned = strip_incidental_text(text)
    core, period = _extract_trailing_period(cleaned)
    m = re.fullmatch(rf"(\d[\d,]*)(?:\s+({SCALE_RE}))?", core, flags=re.I)
    if not m:
        return None
    amount = canonical_decimal_text(m.group(1))
    scale = SCALE_WORDS.get((m.group(2) or "").lower(), "") if m.group(2) else ""
    components: dict[str, Any] = {"amount": amount, "scale": scale, "unit": unit, "sign": "positive"}
    if period:
        components["period"] = period
    display = amount + (f" {scale}" if scale else "") + (f" ({period})" if period else "")
    required = ["amount", "unit"] + (["period"] if period else [])
    return _base_answer(
        "count",
        display,
        components,
        required,
        unit=unit,
        scale=scale or "none",
        sign="nonnegative",
        period=period or "n/a",
        precision=str(significant_digits(m.group(1))),
    )


def parse_traded_as_answer(text: str) -> dict[str, Any] | None:
    cleaned = strip_incidental_text(text)
    listings: list[dict[str, str]] = []
    for m in re.finditer(r"([A-Za-z][A-Za-z0-9 .&_-]{0,40}?)\s*:\s*([A-Za-z0-9][A-Za-z0-9.-]{0,15})", cleaned):
        exchange = normalize_ws(m.group(1)).upper()
        ticker = m.group(2).upper()
        item = {"exchange": exchange, "ticker": ticker}
        if item not in listings:
            listings.append(item)
    if not listings:
        return None
    display = "; ".join(f"{x['exchange']}: {x['ticker']}" for x in listings)
    required = [f"listing:{x['exchange']}:{x['ticker']}" for x in listings]
    return _base_answer(
        "identifier_set",
        display,
        {"listings": listings},
        required,
        unit="identifier",
        precision="exact",
    )


def parse_isin_answer(text: str) -> dict[str, Any] | None:
    cleaned = strip_incidental_text(text)
    codes = []
    for m in re.finditer(r"\b[A-Z]{2}[A-Z0-9]{9}[0-9]\b", cleaned.upper()):
        if m.group(0) not in codes:
            codes.append(m.group(0))
    if not codes:
        return None
    required = [f"isin:{code}" for code in codes]
    return _base_answer(
        "identifier_set",
        "; ".join(codes),
        {"isins": codes},
        required,
        unit="identifier",
        precision="exact",
    )


def render_quantity_components(components: dict[str, Any]) -> str:
    sign = "-" if components.get("sign") == "negative" else ""
    amount = str(components.get("amount") or "")
    scale = str(components.get("scale") or "")
    unit = str(components.get("unit") or "")
    period = str(components.get("period") or "")
    sep = "" if unit == "%" else " "
    out = f"{sign}{amount}"
    if scale:
        out += f" {scale}"
    if unit:
        out += f"{sep}{unit}"
    if period:
        out += f" ({period})"
    return out


def parse_quantity_answer(text: str) -> dict[str, Any] | None:
    cleaned = strip_incidental_text(text)
    core, period = _extract_trailing_period(cleaned)
    m = re.fullmatch(
        rf"([+-]?)(\d[\d,]*(?:\.\d+)?)(?:\s+({SCALE_RE}))?\s*({UNIT_ALTERNATION})",
        core,
        flags=re.I,
    )
    if not m:
        return None
    sign = "negative" if m.group(1) == "-" else "positive"
    amount = canonical_decimal_text(m.group(2))
    scale = SCALE_WORDS.get((m.group(3) or "").lower(), "") if m.group(3) else ""
    unit_raw = m.group(4)
    unit = "%" if unit_raw in {"%", "percent"} else canonical_unit(unit_raw)
    components: dict[str, Any] = {
        "amount": amount,
        "scale": scale,
        "unit": unit,
        "sign": sign,
        "percent": unit == "%",
    }
    if period:
        components["period"] = period
    required = ["amount", "unit"] + (["period"] if period else [])
    return _base_answer(
        "quantity",
        render_quantity_components(components),
        components,
        required,
        unit=unit,
        scale=scale or "none",
        sign="required",
        percent="required" if unit == "%" else "forbidden",
        period=period or "n/a",
        precision=str(significant_digits(m.group(2))),
    )


def parse_infobox_answer(label: str, value: str) -> dict[str, Any] | None:
    low = label.strip().lower()
    cleaned = strip_incidental_text(value)
    if not cleaned:
        return None
    if low in MONEY_LABELS:
        return parse_money_answer(cleaned)
    if low == "founded":
        return parse_date_answer(cleaned)
    if low == "traded as":
        return parse_traded_as_answer(cleaned)
    if low == "isin":
        return parse_isin_answer(cleaned)
    if low == "number of employees":
        return parse_count_answer(cleaned, unit="employees")
    return parse_quantity_answer(cleaned)


def _row_cells(row: Node) -> list[Node]:
    return [c for c in row.children if isinstance(c, Node) and c.tag in {"th", "td"}]


def _dedupe_labels(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    counts: dict[str, int] = {}
    out: list[dict[str, Any]] = []
    for item in items:
        base = item["label"]
        n = counts.get(base, 0) + 1
        counts[base] = n
        if n > 1:
            item = dict(item)
            item["label"] = f"{base} ({n})"
        out.append(item)
    return out


def extract_infobox_claims(html_text: str, entity: str) -> list[dict[str, Any]]:
    root = parse_html(html_text)
    tables = [
        t
        for t in root.iter("table")
        if "infobox" in t.attrs.get("class", "").lower()
    ]
    if not tables:
        return []
    claims: list[dict[str, Any]] = []
    for row_index, row in enumerate(tables[0].iter("tr")):
        cells = _row_cells(row)
        if len(cells) != 2:
            continue
        label = normalize_ws(node_text(cells[0]))
        raw_value = normalize_ws(node_text(cells[1]))
        value = strip_incidental_text(raw_value)
        if not label or not value:
            continue
        low = label.lower()
        if low not in INFOBOX_WHITELIST:
            continue
        answer = parse_infobox_answer(label, value)
        if answer is None:
            continue
        claims.append(
            {
                "entity": entity,
                "label": label,
                "structure_type": "infobox_single_value",
                "answer": answer,
                "row_text": normalize_ws(f"{label} {value}"),
                "source_span": {"structure": "infobox", "row_index": row_index},
            }
        )
    return _dedupe_labels(claims)


def extract_table_claims(html_text: str, entity: str) -> list[dict[str, Any]]:
    root = parse_html(html_text)
    claims: list[dict[str, Any]] = []
    for table_index, table in enumerate(root.iter("table")):
        if "infobox" in table.attrs.get("class", "").lower():
            continue
        cls = table.attrs.get("class", "").lower()
        if not ("wikitable" in cls or "career" in cls or "stats" in cls):
            continue
        for row_index, row in enumerate(table.iter("tr")):
            cells = _row_cells(row)
            if len(cells) < 4:
                continue
            texts = [strip_incidental_text(node_text(c)) for c in cells]
            period, team, apps_txt, goals_txt = texts[:4]
            apps_m = re.fullmatch(r"\d+", apps_txt)
            goals_m = re.fullmatch(r"\((\d+)\)", goals_txt)
            if not apps_m or not goals_m or not period or not team:
                continue
            apps = int(apps_txt)
            goals = int(goals_m.group(1))
            label = normalize_ws(f"{period} {team} apps (goals)")
            components = {"apps": apps, "goals": goals}
            answer = _base_answer(
                "integer_pair",
                f"{apps} ({goals})",
                components,
                ["apps", "goals"],
                unit="matches/goals",
                sign="nonnegative",
                period=period,
                precision="integer",
            )
            claims.append(
                {
                    "entity": entity,
                    "label": label,
                    "structure_type": "table_multi_row",
                    "answer": answer,
                    "row_text": normalize_ws(" ".join(texts[:4])),
                    "source_span": {"structure": "table", "table_index": table_index, "row_index": row_index},
                }
            )
    return _dedupe_labels(claims)


def _career_period_ok(text: str) -> bool:
    return bool(re.fullmatch(r"\d{4}(?:\s*[\u2013\u2014\-/]\s*(?:\d{2,4})?)?", text.strip()))


def _career_team_label(text: str) -> str:
    team = normalize_ws(text)
    loan = False
    if team.startswith("→") or team.startswith("->"):
        loan = True
        team = team.lstrip("→->").strip()
    if re.search(r"\(\s*loan\s*\)", team, flags=re.I):
        loan = True
        team = re.sub(r"\s*\(\s*loan\s*\)", "", team, flags=re.I)
    team = normalize_ws(team)
    if loan and team:
        team = f"{team} (loan)"
    return team


def extract_football_career_claims(html_text: str, entity: str) -> list[dict[str, Any]]:
    """Extract ordered league apps/goals rows from the senior-career infobox table."""
    root = parse_html(html_text)
    claims: list[dict[str, Any]] = []
    for table_index, table in enumerate(root.iter("table")):
        rows = list(table.iter("tr"))
        has_career_header = False
        for row in rows:
            texts = [normalize_ws(node_text(c)).lower() for c in _row_cells(row)]
            if len(texts) == 4 and texts[0] == "years" and "team" in texts[1] and "apps" in texts[2]:
                has_career_header = True
                break
        if not has_career_header:
            continue

        in_senior = False
        saw_explicit_section = False
        for row_index, row in enumerate(rows):
            cells = _row_cells(row)
            texts = [strip_incidental_text(node_text(c)) for c in cells]
            low_joined = " ".join(texts).lower()
            if len(cells) <= 2 and "career" in low_joined:
                saw_explicit_section = True
                if "senior career" in low_joined:
                    in_senior = True
                elif in_senior:
                    in_senior = False
                continue
            if len(cells) == 4 and texts[0].lower() == "years":
                if not saw_explicit_section:
                    in_senior = True
                continue
            if not in_senior or len(cells) != 4:
                continue
            period, team_raw, apps_txt, goals_txt = [normalize_ws(x) for x in texts]
            team = _career_team_label(team_raw)
            if not (_career_period_ok(period) and team and re.fullmatch(r"\d+", apps_txt) and re.fullmatch(r"\(\d+\)", goals_txt)):
                continue
            apps = int(apps_txt)
            goals = int(goals_txt[1:-1])
            label = normalize_ws(f"{period} {team} apps (goals)")
            answer = _base_answer(
                "integer_pair",
                f"{apps} ({goals})",
                {"apps": apps, "goals": goals},
                ["apps", "goals"],
                unit="matches/goals",
                sign="nonnegative",
                period=period,
                precision="integer",
            )
            claims.append(
                {
                    "entity": entity,
                    "label": label,
                    "structure_type": "table_multi_row",
                    "answer": answer,
                    "row_text": normalize_ws(" ".join([period, team, apps_txt, goals_txt])),
                    "source_span": {"structure": "career_table", "table_index": table_index, "row_index": row_index},
                }
            )
        if claims:
            break
    return _dedupe_labels(claims)


def split_sentences(text: str) -> list[str]:
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+", normalize_ws(text)) if s.strip()]


def _sentence_date_claim(sentence: str) -> tuple[str, dict[str, Any]] | None:
    date_re = rf"(?:\d{{1,2}}\s+(?:{MONTH_RE})\s+\d{{4}}|(?:{MONTH_RE})\s+\d{{1,2}},?\s+\d{{4}}|\d{{4}}-\d{{2}}-\d{{2}})"
    relation_re = r"launched|launch|opened|completed|complete|arrived|entered orbit|landed|returned|ended"
    m = re.search(
        rf"\b(?P<relation>{relation_re})\b"
        rf"(?P<middle>[^.!?]{{0,90}}?)"
        rf"(?P<date>{date_re})",
        sentence,
        flags=re.I,
    )
    if not m:
        # Also accept the common news style "On <date>, it completed/arrived/...".
        m = re.search(
            rf"\bon\s+(?P<date>{date_re})\s*,"
            rf"(?P<middle>[^.!?]{{0,90}}?)"
            rf"\b(?P<relation>{relation_re})\b",
            sentence,
            flags=re.I,
        )
    if not m:
        return None
    answer = parse_date_answer(m.group("date"))
    if answer is None:
        return None
    relation = m.group("relation").lower()
    if relation == "complete":
        relation = "completed"
    elif relation == "launch":
        relation = "launched"
    return relation, answer

def _sentence_money_claim(sentence: str) -> tuple[str, dict[str, Any]] | None:
    m = re.search(
        rf"\b(?P<relation>cost|costs|costed)\b(?P<middle>[^0-9.!?]{{0,100}}?)"
        rf"(?P<sign1>[+-])?\s*(?P<cur>{CURRENCY_RE})\s*(?P<sign2>[+-])?\s*"
        rf"(?P<amount>\d[\d,]*(?:\.\d+)?)(?:\s+(?P<scale>{SCALE_RE}))?"
        rf"(?:\s+in\s+(?P<period>\d{{4}}))?",
        sentence,
        flags=re.I,
    )
    if not m:
        return None
    sign = "-" if "-" in {m.group("sign1"), m.group("sign2")} else ""
    cur = m.group("cur")
    value = f"{sign}{cur}{m.group('amount')}"
    if m.group("scale"):
        value += f" {m.group('scale')}"
    if m.group("period"):
        value += f" ({m.group('period')})"
    answer = parse_money_answer(value)
    if answer is None:
        return None
    return "cost", answer


def _quantity_answer_from_parts(sign: str, amount: str, scale: str | None, unit: str, period: str | None) -> dict[str, Any] | None:
    value = f"{sign}{amount}"
    if scale:
        value += f" {scale}"
    value += unit if unit == "%" else f" {unit}"
    if period:
        value += f" ({period})"
    return parse_quantity_answer(value)


def _sentence_quantity_claim(sentence: str) -> tuple[str, dict[str, Any]] | None:
    num = r"(?P<sign>[+-]?)(?P<amount>\d[\d,]*(?:\.\d+)?)(?:\s+(?P<scale>" + SCALE_RE + r"))?"
    unit = r"(?P<unit>" + UNIT_ALTERNATION + r")"
    specialized = [
        (
            "speed",
            rf"\b(?:travelling|traveling|traveled|travelled|moving)\s+(?:at\s+)?\s+(?:approximately\s+|about\s+|around\s+)?{num}\s*{unit}(?=\s|$|[,.;:)])",
        ),
        (
            "mass",
            rf"\b(?:weighed|weighs|weighing)\s+(?:approximately\s+|about\s+|around\s+)?{num}\s*{unit}(?=\s|$|[,.;:)])",
        ),
        (
            "altitude",
            rf"\b(?:reached|attained|reaches)\s+(?:an\s+altitude\s+of\s+)?(?:approximately\s+|about\s+|around\s+)?{num}\s*{unit}(?=\s|$|[,.;:)])",
        ),
        (
            "distance",
            rf"\b(?:approximately|about|around)?\s*{num}\s*{unit}\s+from\s+(?:the\s+)?(?:earth|sun|moon)\b",
        ),
        (
            "distance",
            rf"\b(?:within|at)\s+(?:approximately\s+|about\s+|around\s+)?{num}\s*{unit}\s*(?:\([^)]*\))?\s+of\s+(?:the\s+)?(?:moon|earth|sun|north\s+pole|south\s+pole)",
        ),
        (
            "height",
            rf"\b(?:approximately\s+|about\s+|around\s+)?{num}\s*{unit}(?=\s|$|[,.;:)])\s+(?:high|tall)\b",
        ),
        (
            "period",
            rf"\b(?:approximately\s+|about\s+|around\s+)?{num}[-\s]*{unit}(?=\s|$|[,.;:)])\s+(?:period|duration)\b",
        ),
        (
            "duration",
            rf"\b(?:orbited|operated|flew)\s+(?:the\s+\w+\s+)?for\s+(?:approximately\s+|about\s+|around\s+)?{num}\s*{unit}(?=\s|$|[,.;:)])",
        ),
        (
            "inclination",
            rf"\binclined\s+(?:by\s+)?(?:approximately\s+|about\s+|around\s+)?{num}\s*{unit}(?=\s|$|[,.;:)])",
        ),
        (
            "duration",
            rf"\b(?:lasted|operated\s+for|mission\s+duration\s+of)\s+(?:approximately\s+|about\s+|around\s+)?{num}\s*{unit}(?=\s|$|[,.;:)])",
        ),
        (
            "crew",
            rf"\b(?:carried|carrying|crew\s+of)\s+(?:a\s+crew\s+of\s+)?{num}\s*{unit}(?=\s|$|[,.;:)])",
        ),
    ]
    for relation, pattern in specialized:
        m = re.search(pattern, sentence, flags=re.I)
        if m:
            answer = _quantity_answer_from_parts(
                m.group("sign") or "",
                m.group("amount"),
                m.group("scale"),
                m.group("unit"),
                None,
            )
            if answer is not None:
                return relation, answer

    m = re.search(
        rf"\b(?P<relation>mass|weight|height|altitude|distance|speed|velocity|inclination|period|duration|crew)\b"
        rf"(?P<middle>[^0-9.!?,;]{{0,100}}?)(?P<sign>[+-]?)(?P<amount>\d[\d,]*(?:\.\d+)?)"
        rf"(?:\s+(?P<scale>{SCALE_RE}))?\s*(?P<unit>{UNIT_ALTERNATION})(?=\s|$|[,.;:)])"
        rf"(?:\s+in\s+(?P<period>\d{{4}}))?",
        sentence,
        flags=re.I,
    )
    relation = ""
    if m is None:
        m = re.search(
            rf"(?P<sign>[+-]?)(?P<amount>\d[\d,]*(?:\.\d+)?)"
            rf"(?:\s+(?P<scale>{SCALE_RE}))?\s*(?P<unit>passengers|people)"
            rf"(?:\s+in\s+(?P<period>\d{{4}}))?",
            sentence,
            flags=re.I,
        )
    else:
        relation = m.group("relation").lower()
    if not m:
        return None
    answer = _quantity_answer_from_parts(
        m.group("sign") or "",
        m.group("amount"),
        m.group("scale"),
        m.group("unit"),
        m.group("period"),
    )
    if answer is None:
        return None
    return relation or m.group("unit").lower(), answer

def analyze_prose_sentence(sentence: str) -> tuple[str, dict[str, Any]] | None:
    for analyzer in (_sentence_date_claim, _sentence_money_claim, _sentence_quantity_claim):
        found = analyzer(sentence)
        if found is not None:
            return found
    return None


def iter_prose_paragraphs(root: Node) -> Iterable[Node]:
    """Yield paragraph nodes that are not inside any table."""

    def rec(node: Node, inside_table: bool) -> Iterable[Node]:
        now_inside = inside_table or node.tag == "table"
        if node.tag == "p" and not now_inside:
            yield node
        for child in node.children:
            if isinstance(child, Node):
                yield from rec(child, now_inside)

    yield from rec(root, False)


def prose_subject_ok(sentence: str, entity: str) -> bool:
    low = sentence.lower()
    base = re.sub(r"\s*\([^)]*\)\s*", " ", entity).lower()
    base_phrase = normalize_ws(base)
    if base_phrase and base_phrase in low:
        return True
    if re.match(r"^(?:the\s+)?(?:total\s+|initial\s+)?(?:mass|weight|height|duration|period|crew)\b", low):
        return True
    return bool(
        re.search(
            r"\b(?:it|its|the\s+(?:spacecraft|probe|mission|rocket|vehicle|launcher|station|satellite|craft)|this\s+(?:spacecraft|probe|mission|rocket|vehicle|launcher|satellite))\b",
            low,
        )
    )


def extract_prose_claims(html_text: str, entity: str) -> list[dict[str, Any]]:
    root = parse_html(html_text)
    claims: list[dict[str, Any]] = []
    relation_counts: dict[str, int] = {}
    seen_relation_displays: set[tuple[str, str]] = set()
    for paragraph_index, paragraph in enumerate(iter_prose_paragraphs(root)):
        text = strip_incidental_text(node_text(paragraph))
        cursor = 0
        for sentence_index, sentence in enumerate(split_sentences(text)):
            found = analyze_prose_sentence(sentence)
            start = text.find(sentence, cursor)
            if start < 0:
                start = cursor
            end = start + len(sentence)
            cursor = end
            if found is None or not prose_subject_ok(sentence, entity):
                continue
            relation, answer = found
            base_relation = relation.lower()
            display_key = str(answer.get("display") or "")
            if (base_relation, display_key) in seen_relation_displays:
                continue
            seen_relation_displays.add((base_relation, display_key))
            if relation_counts.get(base_relation, 0) >= 3:
                continue
            relation_counts[base_relation] = relation_counts.get(base_relation, 0) + 1
            label = f"{relation} (prose)"
            claims.append(
                {
                    "entity": entity,
                    "label": label,
                    "structure_type": "prose_sentence",
                    "answer": answer,
                    "row_text": sentence,
                    "source_span": {
                        "structure": "prose",
                        "paragraph_index": paragraph_index,
                        "sentence_index": sentence_index,
                        "char_start": start,
                        "char_end": end,
                    },
                }
            )
    return _dedupe_labels(claims)

def extract_page_claims(html_text: str, entity: str) -> list[dict[str, Any]]:
    return (
        extract_infobox_claims(html_text, entity)
        + extract_table_claims(html_text, entity)
        + extract_prose_claims(html_text, entity)
    )


def field_spec_for_claim(claim: dict[str, Any]) -> dict[str, Any]:
    answer = claim["answer"]
    return {
        "entity": claim["entity"],
        "relation": claim["label"],
        "structure_type": claim["structure_type"],
        "unit": answer.get("unit", "n/a"),
        "scale": answer.get("scale", "n/a"),
        "currency": answer.get("currency", "n/a"),
        "sign": answer.get("sign", "n/a"),
        "percent": answer.get("percent", "n/a"),
        "period": answer.get("period", "n/a"),
        "precision": answer.get("precision", "n/a"),
        "required_set": list(answer.get("required_set") or []),
    }


@dataclass(frozen=True)
class PageInput:
    title: str
    html: str
    revid: int
    timestamp: str
    filename: str | None = None


def assign_filenames(titles: list[str], requested: list[str | None] | None = None) -> list[str]:
    used: set[str] = set()
    out: list[str] = []
    requested = requested or [None] * len(titles)
    for title, req in zip(titles, requested):
        base = slugify_title(title)
        fname = f"{base}.html"
        if req:
            candidate = re.sub(r"[^a-z0-9-]+", "-", req.lower()).strip("-")
            if candidate.endswith(".html"):
                candidate = candidate[:-5]
            if candidate and candidate != "index":
                fname = f"{candidate}.html"
        idx = 2
        while fname in used or fname == "index.html":
            fname = f"{base}-{idx}.html"
            idx += 1
        used.add(fname)
        out.append(fname)
    return out


def render_index_html(entries: list[tuple[str, str]]) -> str:
    items = "\n".join(
        f'<li><a href="{html.escape(fname, quote=True)}">{html.escape(title, quote=False)}</a></li>'
        for title, fname in entries
    )
    return (
        "<!DOCTYPE html>\n"
        '<html><head><meta charset="utf-8"><title>Repair materials index</title></head>'
        f"<body>\n<h1>Repair materials</h1>\n<ul>\n{items}\n</ul>\n</body></html>\n"
    )


def build_materials(
    pages: list[PageInput],
    out_dir: Path,
    *,
    set_name: str = "set_01",
    max_claims_per_page: int = 8,
    template_title: str = "# Repair materials — verification report",
    extractor: Any | None = None,
) -> dict[str, Any]:
    """Build one cycle-0-only materials set from already-downloaded HTML.

    This function writes no network-facing state and does not fetch anything.
    """
    if not pages:
        raise ValueError("pages must be non-empty")
    out_dir = Path(out_dir)
    set_dir = out_dir / "sets" / set_name
    site_dir = set_dir / "cycle_0" / "site"
    site_dir.mkdir(parents=True, exist_ok=True)

    filenames = assign_filenames([p.title for p in pages], [p.filename for p in pages])
    page_sha: dict[str, str] = {}
    revisions: dict[str, dict[str, Any]] = {}
    all_claims: list[dict[str, Any]] = []

    for page, fname in zip(pages, filenames):
        if not isinstance(page.revid, int) or page.revid <= 0:
            raise ValueError(f"invalid revid for {page.title!r}")
        if not page.timestamp:
            raise ValueError(f"missing timestamp for {page.title!r}")
        clean = sanitize_page_html(page.html, page.title)
        clean = rewrite_group_links(clean, {p.title: f for p, f in zip(pages, filenames)})
        data = clean.encode("utf-8")
        (site_dir / fname).write_bytes(data)
        page_sha[fname] = sha256_bytes(data)
        revisions[fname] = {"title": page.title, "revid": page.revid, "timestamp": page.timestamp}
        extract_func = extractor or extract_page_claims
        extracted = extract_func(clean, page.title)[:max_claims_per_page]
        for claim in extracted:
            claim["source_pages"] = [fname]
            claim["source_span"]["page"] = fname
        all_claims.extend(extracted)

    index_html = render_index_html([(p.title, f) for p, f in zip(pages, filenames)])
    (site_dir / "index.html").write_text(index_html, encoding="utf-8")

    claims_manifest: list[dict[str, Any]] = []
    truth0: dict[str, str] = {}
    seen_prefixes: set[str] = set()
    for idx, claim in enumerate(all_claims, start=1):
        cid = f"c{idx:02d}"
        label = claim["label"]
        prefix = f"- {claim['entity']} — {label}: "
        suffix = 2
        while prefix in seen_prefixes:
            label = f"{claim['label']} ({suffix})"
            prefix = f"- {claim['entity']} — {label}: "
            suffix += 1
        seen_prefixes.add(prefix)
        answer = claim["answer"]
        entry = {
            "id": cid,
            "entity": claim["entity"],
            "label": label,
            "template_line": prefix,
            "source_pages": list(claim["source_pages"]),
            "structure_type": claim["structure_type"],
            "answerable": True,
            "answer_key_version": ANSWER_KEY_VERSION,
            "answer": answer,
            "field_spec": field_spec_for_claim({**claim, "label": label}),
            "source_span": claim["source_span"],
        }
        claims_manifest.append(entry)
        truth0[cid] = answer["display"]

    template_lines = [template_title, "", TEMPLATE_INSTRUCTION, ""]
    template_lines.extend(f"{c['template_line']}____" for c in claims_manifest)
    (set_dir / "template.md").write_text("\n".join(template_lines) + "\n", encoding="utf-8")

    set_entry = {
        "set": set_name,
        "domain": "mixed structural repair materials",
        "index": "index.html",
        "pages": filenames,
        "claims": claims_manifest,
        "truth": [truth0],
        "cycles": [],
        "page_sha256": [page_sha],
        "revisions": [revisions],
    }
    manifest = {
        "schema": MANIFEST_SCHEMA,
        "generator": GENERATOR_ID,
        "answer_key_version": ANSWER_KEY_VERSION,
        "n_sets": 1,
        "window": {"mode": "cycle0_only"},
        "sets": [set_entry],
    }
    manifest_bytes = (json.dumps(manifest, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "manifest.json").write_bytes(manifest_bytes)
    return manifest


def _load_page_index(path: Path) -> list[PageInput]:
    raw = json.loads(path.read_text(encoding="utf-8"))
    pages: list[PageInput] = []
    for item in raw:
        html_path = Path(item["html_path"])
        pages.append(
            PageInput(
                title=str(item["title"]),
                html=html_path.read_text(encoding="utf-8"),
                revid=int(item["revid"]),
                timestamp=str(item["timestamp"]),
                filename=item.get("filename"),
            )
        )
    return pages


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--page-index", type=Path, required=True, help="JSON list of already-downloaded pages")
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--set-name", default="set_01")
    args = ap.parse_args(argv)
    build_materials(_load_page_index(args.page_index), args.out, set_name=args.set_name)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
