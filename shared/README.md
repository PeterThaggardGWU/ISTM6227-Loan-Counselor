# shared — the case-file schema

The borrower profile, scenario and case-file definitions that every component
uses (`mrn_shared`). Draft v0.1: fields marked PROVISIONAL depend on the Risk
model, which is still being designed.

- `schema.py` — the data structures (Pydantic models)
- `derive.py` — loan amount, LTV, the full monthly housing payment and back-end DTI.
  Each payment part uses the best source available, and records it:
  - property tax: the listing's figure > county average > state average > fallback rate
  - insurance: the borrower's quote > estimate (house or condo rate)
  - mortgage insurance: none at LTV 80% or less > estimate from LTV and credit score
- `mortgage_insurance.py` — the mortgage-insurance rate grid (one published rate
  card at standard Fannie Mae coverage; an estimate, not a quote)
- `property_tax.py` — effective property-tax rates by county and state, from the
  Census Bureau's American Community Survey (2020–2024)
- `changes.py` — applies what-if changes ("purchase.down_payment": 80000,
  "finances.remove_debt": "car loan") and re-validates the result

Install it into a component's virtual environment from that component's folder:

```bash
pip install -e ../shared
```

## Rebuilding the property-tax table

`src/mrn_shared/data/property_tax_rates.csv` (52 states, 3,207 counties) is built
from data.census.gov downloads saved in `data_raw/`:

- tables **B25103** (median real estate taxes paid) and **B25077** (median home value),
- **ACS 5-Year Estimates Detailed Tables, 2024** (= 2020–2024),
- geography: all states, and all counties in the United States; one file may hold both.

```bash
python scripts/build_property_tax_table.py
```

When the 2021–2025 5-year estimates come out, download the same tables again,
replace the files in `data_raw/`, rerun the script, and update `VINTAGE` in
`src/mrn_shared/property_tax.py`.

Run the tests with `python -m pytest` from this folder.
