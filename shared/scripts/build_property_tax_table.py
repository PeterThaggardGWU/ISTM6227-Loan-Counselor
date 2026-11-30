"""Build src/mrn_shared/data/property_tax_rates.csv from Census table downloads.

Inputs: CSV downloads from data.census.gov saved in shared/data_raw/ (any file names):
  - table B25103 (median real estate taxes paid) and table B25077 (median home value),
  - ACS 5-Year Estimates Detailed Tables, 2024 (= 2020-2024),
  - geography: all states, and all counties in the United States.
A file may hold states, counties or both; rows are merged by GEO_ID
(0400000USss = state, 0500000USsssccc = county). Each download has a second header
row (labels) and margin-of-error columns; both are ignored.

Effective rate = median real estate taxes paid / median home value (owner-occupied).
"-" (no data) rows are skipped. The ACS codes the ends of the tax range: "10,000+"
($10,000 or more) and "200-" (under $200). Those rows are kept at the coded value and
flagged in `coding_note`, since their rates are approximate.

Run from shared/:  python scripts/build_property_tax_table.py
"""
import csv
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data_raw"
OUT = ROOT / "src" / "mrn_shared" / "data" / "property_tax_rates.csv"
TAX, VALUE = "B25103_001E", "B25077_001E"
LEVELS = {"0400000US": "state", "0500000US": "county"}


def parse(v: str):
    """('5539') -> (5539, ''); ('10,000+') -> (10000, 'top-coded'); ('-') -> (None, '')"""
    v = v.strip()
    m = re.fullmatch(r"([\d,]+)([+-]?)", v)
    if not m:
        return None, ""
    note = {"+": "top-coded", "-": "bottom-coded"}.get(m.group(2), "")
    return int(m.group(1).replace(",", "")), note


def read_all() -> dict[str, dict]:
    merged: dict[str, dict] = {}
    files = sorted(RAW.glob("*.csv"))
    if not files:
        raise SystemExit(f"No CSV files in {RAW}")
    for path in files:
        with path.open(encoding="utf-8-sig", newline="") as f:
            rows = list(csv.reader(f))
        header, body = rows[0], rows[2:]          # rows[1] is the label row
        ix = {h: i for i, h in enumerate(header)}
        found = [v for v in (TAX, VALUE) if v in ix]
        for r in body:
            geo = r[ix["GEO_ID"]]
            rec = merged.setdefault(geo, {"name": r[ix["NAME"]]})
            for var in found:
                rec[var] = r[ix[var]]
        print(f"{path.name}: {len(body)} rows, columns {found}")
    return merged


def main():
    out, skipped = [], 0
    for geo, rec in sorted(read_all().items()):
        level = LEVELS.get(geo[:9])
        if level is None or TAX not in rec or VALUE not in rec:
            skipped += 1
            continue
        (tax, tax_note), (value, value_note) = parse(rec[TAX]), parse(rec[VALUE])
        if not tax or not value:
            skipped += 1
            continue
        notes = [f"tax {tax_note}" for _ in [0] if tax_note] + [f"value {value_note}" for _ in [0] if value_note]
        out.append({"level": level, "fips": geo[9:], "name": rec["name"], "median_tax": tax,
                    "median_value": value, "rate_pct": round(100 * tax / value, 3),
                    "coding_note": "; ".join(notes)})
    OUT.parent.mkdir(parents=True, exist_ok=True)
    with OUT.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(out[0]))
        w.writeheader()
        w.writerows(out)
    n = {lv: sum(r["level"] == lv for r in out) for lv in ("state", "county")}
    print(f"wrote {OUT.relative_to(ROOT)}: {n['state']} states, {n['county']} counties; "
          f"{sum(bool(r['coding_note']) for r in out)} flagged as coded; {skipped} skipped (no data)")


if __name__ == "__main__":
    main()
