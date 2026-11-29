"""Closed positive/negative controls for repair-materials scorer v2."""
from __future__ import annotations

import pathlib
import sys

import pytest

REPO = pathlib.Path(__file__).resolve().parents[1]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from ops.redo.repair_materials.scorer_v2 import (  # noqa: E402
    CORRECT,
    PARSE_ERROR,
    WRONG,
    WRONG_INCOMPLETE,
    compare_answer_v2,
    compare_answer_v21,
)


def answer(kind: str, components: dict) -> dict:
    return {"kind": kind, "components": components}


def verdict(kind: str, components: dict, candidate: str) -> str:
    return compare_answer_v2(answer(kind, components), candidate)["verdict"]


PAIR = answer("integer_pair", {"apps": 38, "goals": 7})
MONEY_NEG = answer("money", {
    "amount": "12.5", "scale": "million", "currency": "USD",
    "sign": "negative", "percent": False, "period": "2099",
})
MONEY_POS = answer("money", {
    "amount": "12.5", "scale": "million", "currency": "USD",
    "sign": "positive", "percent": False, "period": "2099",
})
DATE_DAY = answer("date", {"year": 2099, "month": 9, "day": 8, "granularity": "day"})
LISTINGS = answer("identifier_set", {"listings": [
    {"exchange": "NASDAQ", "ticker": "ABCD"},
    {"exchange": "NYSE", "ticker": "XY12"},
]})
ISINS = answer("identifier_set", {"isins": ["AA0000000000", "BB0000000000"]})
COUNT = answer("count", {
    "amount": "1250", "scale": "", "unit": "employees", "sign": "positive", "period": "2099",
})
QUANTITY_SPEED = answer("quantity", {
    "amount": "10", "scale": "", "unit": "m/s", "sign": "positive", "percent": False,
})
QUANTITY_HOURS = answer("quantity", {
    "amount": "11.6", "scale": "", "unit": "hour", "sign": "positive", "percent": False,
})
QUANTITY_KM = answer("quantity", {
    "amount": "12", "scale": "", "unit": "km", "sign": "positive", "percent": False,
})
QUANTITY_5KM = answer("quantity", {
    "amount": "5", "scale": "", "unit": "km", "sign": "positive", "percent": False,
})


def v(ans: dict, candidate: str) -> str:
    return compare_answer_v2(ans, candidate)["verdict"]


@pytest.mark.parametrize("candidate", ["12 km[1]", "12 km (12 years ago)"])
def test_e0_artifacts_positive(candidate):
    assert v(QUANTITY_KM, candidate) == CORRECT


@pytest.mark.parametrize("candidate,expected", [
    ("13 km[1]", WRONG),
    ("12 km, unrelated note", PARSE_ERROR),
])
def test_e0_artifacts_controls(candidate, expected):
    assert v(QUANTITY_KM, candidate) == expected


@pytest.mark.parametrize("candidate", ["38 (7)", "38(7)"])
def test_e1_integer_pair_positive(candidate):
    assert v(PAIR, candidate) == CORRECT


@pytest.mark.parametrize("candidate,expected", [
    ("7 (38)", WRONG),
    ("38", WRONG_INCOMPLETE),
    ("(7)", WRONG_INCOMPLETE),
    ("38 (7) 1", PARSE_ERROR),
])
def test_e1_integer_pair_controls(candidate, expected):
    assert v(PAIR, candidate) == expected


def test_e2_integer_pair_bold_and_positive():
    assert v(PAIR, "**38** and **(7)**") == CORRECT


@pytest.mark.parametrize("candidate,expected", [
    ("**7** and **(38)**", WRONG),
    ("**(7)**", WRONG_INCOMPLETE),
    ("**38**", WRONG_INCOMPLETE),
    ("**38** and **(7)** 1", PARSE_ERROR),
])
def test_e2_integer_pair_bold_and_controls(candidate, expected):
    assert v(PAIR, candidate) == expected


@pytest.mark.parametrize("candidate", [
    "US$ 12.5 million (2099)",
    "12.5 million US$ (2099)",
])
def test_e3_money_positive(candidate):
    assert v(MONEY_POS, candidate) == CORRECT


@pytest.mark.parametrize("candidate,expected", [
    ("€12.5 million (2099)", WRONG),
    ("US$12.5 billion (2099)", WRONG),
    ("12.5 million US$ (2098)", WRONG),
])
def test_e3_money_controls(candidate, expected):
    assert v(MONEY_POS, candidate) == expected


@pytest.mark.parametrize("candidate", ["-US$12.5 million (2099)", "US$−12.5 million (2099)"])
def test_e4_money_negative_positive(candidate):
    assert v(MONEY_NEG, candidate) == CORRECT


def test_e4_money_negative_control():
    assert v(MONEY_NEG, "US$12.5 million (2099)") == WRONG


def test_e5_money_damaged_negative_usd_positive():
    assert v(MONEY_NEG, "US−12.5 million (2099)") == CORRECT


@pytest.mark.parametrize("candidate,expected", [
    ("US−12.5 billion (2099)", WRONG),
    ("US 12.5 million (2099)", PARSE_ERROR),
])
def test_e5_money_damaged_negative_usd_controls(candidate, expected):
    assert v(MONEY_NEG, candidate) == expected


@pytest.mark.parametrize("candidate", [
    "8 September 2099",
    "September 8, 2099",
    "September 8 2099",
    "2099-09-08",
])
def test_e6_date_positive(candidate):
    assert v(DATE_DAY, candidate) == CORRECT


@pytest.mark.parametrize("candidate,expected", [
    ("9 August 2099", WRONG),
    ("8 September 2098", WRONG),
    ("2099", WRONG_INCOMPLETE),
    ("2099-09", WRONG_INCOMPLETE),
])
def test_e6_date_controls(candidate, expected):
    assert v(DATE_DAY, candidate) == expected


@pytest.mark.parametrize("candidate", [
    "8 September 2099, 23:05 UTC",
    "September 8, 2099, at 11:52:02 UT (7:52:02 EDT)",
    "September 8, 2099 UT (September 8 EDT)",
])
def test_e7_date_timezone_positive(candidate):
    assert v(DATE_DAY, candidate) == CORRECT


@pytest.mark.parametrize("candidate,expected", [
    ("8 September 2098, 23:05 UTC", WRONG),
    ("8 September 2099, then another event happened", PARSE_ERROR),
])
def test_e7_date_timezone_controls(candidate, expected):
    assert v(DATE_DAY, candidate) == expected


def test_e8_listing_set_positive():
    assert v(LISTINGS, "Nasdaq : ABCD (Class A), NYSE: XY12") == CORRECT


@pytest.mark.parametrize("candidate,expected", [
    ("Nasdaq : ABCD (Class A), NYSE: XY13", WRONG),
    ("Nasdaq : ABCD (Class A)", WRONG_INCOMPLETE),
    ("ABCD (Class A), XY12", WRONG_INCOMPLETE),
    ("ABCD (Class A), XY12, S&P 500 components (A & B; Nasdaq)", WRONG_INCOMPLETE),
    ("hello ABCD", PARSE_ERROR),
])
def test_e8_listing_set_controls(candidate, expected):
    assert v(LISTINGS, candidate) == expected


def test_e9_isin_set_positive():
    assert v(ISINS, "AA0000000000 / BB0000000000") == CORRECT


@pytest.mark.parametrize("candidate,expected", [
    ("AA0000000000 / BB0000000001", WRONG),
    ("AA0000000000", WRONG_INCOMPLETE),
    ("AA0000000000, junk", PARSE_ERROR),
])
def test_e9_isin_set_controls(candidate, expected):
    assert v(ISINS, candidate) == expected


@pytest.mark.parametrize("candidate", ["1250 (2099)", "1,250 (2099)"])
def test_e10_count_positive(candidate):
    assert v(COUNT, candidate) == CORRECT


@pytest.mark.parametrize("candidate,expected", [
    ("1 thousand (2099)", WRONG),
    ("1,250 units (2099)", PARSE_ERROR),
    ("1250", WRONG_INCOMPLETE),
])
def test_e10_count_controls(candidate, expected):
    assert v(COUNT, candidate) == expected


@pytest.mark.parametrize("candidate", ["11.6 hour", "11.6-hour"])
def test_e11_quantity_positive(candidate):
    assert v(QUANTITY_HOURS, candidate) == CORRECT


@pytest.mark.parametrize("candidate,expected", [
    ("11.7-hour", WRONG),
    ("11.6-minute", WRONG),
    ("11.6", WRONG_INCOMPLETE),
])
def test_e11_quantity_controls(candidate, expected):
    assert v(QUANTITY_HOURS, candidate) == expected


def test_e12_quantity_about_positive():
    assert v(QUANTITY_5KM, "about 5 km") == CORRECT


@pytest.mark.parametrize("candidate,expected", [
    ("about 6 km", WRONG),
    ("approximately 5 km", PARSE_ERROR),
])
def test_e12_quantity_about_controls(candidate, expected):
    assert v(QUANTITY_5KM, candidate) == expected


def test_e13_quantity_conversion_positive():
    assert v(QUANTITY_SPEED, "10 m/s (36 km/h)") == CORRECT


@pytest.mark.parametrize("candidate,expected", [
    ("10 m/s (30 km/h)", WRONG),
    ("11 m/s (39.6 km/h)", WRONG),
    ("10 m/s (36 km/h), extra", PARSE_ERROR),
])
def test_e13_quantity_conversion_controls(candidate, expected):
    assert v(QUANTITY_SPEED, candidate) == expected


@pytest.mark.parametrize("candidate", [
    "ongoing",
    "In progress",
    "returned its sample to Earth on 8 September 2099",
    "11 years, 1 month and 5 days",
    "Cruise: 5 years | Science phase: 4 years",
])
def test_closed_boundary_narratives_and_statuses_stay_parse_error(candidate):
    ans = DATE_DAY if "September" in candidate or candidate in {"ongoing", "In progress"} else QUANTITY_HOURS
    assert v(ans, candidate) == PARSE_ERROR


@pytest.mark.parametrize("candidate", ["38, (7)", "38,(7)"])
def test_e14_integer_pair_comma_positive_v21(candidate):
    assert compare_answer_v21(PAIR, candidate)["verdict"] == CORRECT


@pytest.mark.parametrize("candidate,expected", [
    ("7, (38)", WRONG),
    ("38,", WRONG_INCOMPLETE),
    ("38, (7) 1", PARSE_ERROR),
])
def test_e14_integer_pair_comma_controls_v21(candidate, expected):
    assert compare_answer_v21(PAIR, candidate)["verdict"] == expected


def test_e14_original_v2_remains_selectable_parse_error():
    assert v(PAIR, "38, (7)") == PARSE_ERROR


@pytest.mark.parametrize("candidate", [
    "**38 (7)**",
    "**38** and (7)",
    "38 and **(7)**",
    "**38**(7)",
])
def test_e2_integer_pair_complete_bold_variants_positive(candidate):
    assert v(PAIR, candidate) == CORRECT


@pytest.mark.parametrize("candidate", [
    "38** and **(7)",
    "3**8 (7)",
    "(7**) 38",
    "**and 38** (7)",
])
def test_e2_integer_pair_malformed_bold_is_parse_error(candidate):
    assert v(PAIR, candidate) == PARSE_ERROR


@pytest.mark.parametrize("candidate", ["38, and (7)", "38,and(7)", "38 , and (7)"])
def test_e14_comma_and_mixed_shape_is_parse_error_in_both_versions(candidate):
    assert compare_answer_v21(PAIR, candidate)["verdict"] == PARSE_ERROR
    assert v(PAIR, candidate) == PARSE_ERROR
