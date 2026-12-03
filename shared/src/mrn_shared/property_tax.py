"""Effective property-tax rates by county (fallback: state), from the Census Bureau's
American Community Survey: median real estate taxes paid (B25103) / median home value
(B25077), 2020-2024 5-year estimates.

These are area AVERAGES, not the tax on a particular home; a listing's actual tax
figure is better and overrides this (Purchase.annual_property_tax).

The table (data/property_tax_rates.csv) is built by scripts/build_property_tax_table.py
from data.census.gov downloads saved in data_raw/. If it is missing, lookups return None.
Rows the Census top- or bottom-codes ("10,000+", "200-") carry a coding_note.
Note: since 2022 the ACS reports Connecticut by planning region, not county, so
Connecticut's old county FIPS codes fall back to the state rate.
"""
from __future__ import annotations

import csv
from functools import lru_cache
from pathlib import Path
from typing import Optional

TABLE = Path(__file__).resolve().parent / "data" / "property_tax_rates.csv"
VINTAGE = "ACS 2020-2024"

STATE_FIPS = {
    "AL": "01", "AK": "02", "AZ": "04", "AR": "05", "CA": "06", "CO": "08", "CT": "09", "DE": "10",
    "DC": "11", "FL": "12", "GA": "13", "HI": "15", "ID": "16", "IL": "17", "IN": "18", "IA": "19",
    "KS": "20", "KY": "21", "LA": "22", "ME": "23", "MD": "24", "MA": "25", "MI": "26", "MN": "27",
    "MS": "28", "MO": "29", "MT": "30", "NE": "31", "NV": "32", "NH": "33", "NJ": "34", "NM": "35",
    "NY": "36", "NC": "37", "ND": "38", "OH": "39", "OK": "40", "OR": "41", "PA": "42", "RI": "44",
    "SC": "45", "SD": "46", "TN": "47", "TX": "48", "UT": "49", "VT": "50", "VA": "51", "WA": "53",
    "WV": "54", "WI": "55", "WY": "56", "PR": "72",
}


@lru_cache(maxsize=1)
def _table(path: str = str(TABLE)) -> dict[str, dict]:
    p = Path(path)
    if not p.exists():
        return {}
    with p.open(newline="", encoding="utf-8") as f:
        return {row["fips"]: row for row in csv.DictReader(f)}


def lookup(county_fips: Optional[str], state: Optional[str]) -> Optional[tuple[float, str]]:
    """(annual rate as % of value, plain description) for the county, else the state; None if unknown."""
    table = _table()
    if county_fips and county_fips in table:
        r = table[county_fips]
        return float(r["rate_pct"]), f"{r['name']} average ({VINTAGE})"
    state_fips = STATE_FIPS.get((state or "").upper())
    if state_fips and state_fips in table:
        r = table[state_fips]
        return float(r["rate_pct"]), f"{r['name']} state average ({VINTAGE})"
    return None
