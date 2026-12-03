"""Fictional borrowers for demos and tests."""
import copy

# "townhouse" without PUD/condo: Intake will ask which (the demo shows this question).
TOWNHOUSE_MONTGOMERY = {
    "borrower": {"num_borrowers": 1, "credit_score": 715, "first_time_buyer": True,
                 "current_state": "DC"},
    "finances": {"annual_income": 120000, "savings": 90000,
                 "monthly_debts": [{"name": "car loan", "monthly_payment": 776, "balance": 18000},
                                   {"name": "student loan", "monthly_payment": 250}]},
    "purchase": {"target_state": "MD", "target_county_fips": "24031",
                 "target_county_name": "Montgomery County", "property_type": "townhouse",
                 "hoa_monthly": 100,
                 "purchase_price": 450000, "down_payment": 67500},
}

# The same borrower with the ownership type answered: Intake asks nothing.
TOWNHOUSE_MONTGOMERY_PUD = copy.deepcopy(TOWNHOUSE_MONTGOMERY)
TOWNHOUSE_MONTGOMERY_PUD["purchase"]["property_type"] = "townhouse_pud"


# ── Demo personas (M1) ─────────────────────────────────────────────────────────
# Fictional borrowers, each showing a different behavior. Each has:
#   profile   a dict for BorrowerProfile (the missing-info one is incomplete on purpose)
#   shows     what the persona demonstrates, in one line
#   intake    the reply to Intake's questions (one reply answers all of them)
#   what_ifs  scripted borrower replies after the first report (demo.py, evaluation)
#   expect    the baseline signals with stand-in specialists and the test settings
#             (tests/conftest.py: 6.5% rate); the real models can differ (tests/test_personas.py)

def _persona(name, title, shows, profile, what_ifs, expect, intake=None):
    return name, {"title": title, "shows": shows, "profile": profile, "what_ifs": what_ifs,
                  "expect": expect, "intake": intake or {}}


PERSONAS = dict([
    _persona(
        "montgomery", "Montgomery County townhouse",
        "The main demo: Intake asks PUD or condo. With the real models, approval looks fine but payment risk is red.",
        TOWNHOUSE_MONTGOMERY,
        [{"action": "what_if", "label": "20% down, car loan paid off",
          "changes": {"purchase.down_payment": 90000, "finances.remove_debt": "car loan"}}],
        {"approval": "green", "sustainability": "green"},        # real models: green / red
        intake={"purchase": {"property_type": "townhouse_pud"}}),
    _persona(
        "strong", "Strong Fairfax buyer",
        "A well-prepared borrower: green on both questions, nothing for a counselor to flag.",
        {"borrower": {"num_borrowers": 1, "credit_score": 790, "first_time_buyer": True, "current_state": "VA"},
         "finances": {"annual_income": 210000, "savings": 190000,
                      "monthly_debts": [{"name": "student loan", "monthly_payment": 300, "balance": 22000}]},
         "purchase": {"target_state": "VA", "target_county_fips": "51059", "target_county_name": "Fairfax County",
                      "property_type": "single_family", "purchase_price": 600000, "down_payment": 120000}},
        [{"action": "what_if", "label": "A $650,000 home", "changes": {"purchase.purchase_price": 650000}}],
        {"approval": "green", "sustainability": "green"}),
    _persona(
        "dc_condo", "DC condo, small down payment",
        "5% down on a condo: mortgage insurance, condo insurance and dues, and condo guideline citations.",
        {"borrower": {"num_borrowers": 1, "credit_score": 725, "first_time_buyer": True, "current_state": "DC"},
         "finances": {"annual_income": 118000, "savings": 45000,
                      "monthly_debts": [{"name": "student loan", "monthly_payment": 350, "balance": 38000}]},
         "purchase": {"target_state": "DC", "target_county_fips": "11001",
                      "target_county_name": "District of Columbia", "property_type": "condo",
                      "purchase_price": 400000, "down_payment": 20000, "hoa_monthly": 450}},
        [{"action": "what_if", "label": "A $340,000 condo", "changes": {"purchase.purchase_price": 340000}}],
        {"approval": "green", "sustainability": "yellow"}),
    _persona(
        "fha", "FHA buyer in Prince George's",
        "An FHA loan: Lender Match still runs, but payment risk is \"not assessed\" (the model covers conventional loans only).",
        {"borrower": {"num_borrowers": 1, "credit_score": 640, "first_time_buyer": True, "current_state": "MD"},
         "finances": {"annual_income": 98000, "savings": 25000,
                      "monthly_debts": [{"name": "car loan", "monthly_payment": 400, "balance": 12000}]},
         "purchase": {"target_state": "MD", "target_county_fips": "24033",
                      "target_county_name": "Prince George's County", "property_type": "townhouse_pud",
                      "purchase_price": 340000, "down_payment": 11900, "hoa_monthly": 90, "loan_type": "fha"}},
        [{"action": "what_if", "label": "Conventional with 5% down",
          "changes": {"purchase.loan_type": "conventional", "purchase.down_payment": 17000}}],
        {"approval": "yellow", "sustainability": "not_assessed"}),
    _persona(
        "high_dti", "Stretched Loudoun buyer",
        "Too much debt for the price: red, then a what-if that brings debt-to-income down.",
        {"borrower": {"num_borrowers": 1, "credit_score": 670, "first_time_buyer": True, "current_state": "VA"},
         "finances": {"annual_income": 125000, "savings": 75000,
                      "monthly_debts": [{"name": "car loan", "monthly_payment": 650, "balance": 21000},
                                        {"name": "credit card", "monthly_payment": 300, "balance": 9000}]},
         "purchase": {"target_state": "VA", "target_county_fips": "51107", "target_county_name": "Loudoun County",
                      "property_type": "single_family", "purchase_price": 520000, "down_payment": 52000}},
        [{"action": "what_if", "label": "A $440,000 home, credit card paid off",
          "changes": {"purchase.purchase_price": 440000, "finances.remove_debt": "credit card"}}],
        {"approval": "yellow", "sustainability": "red"}),
    _persona(
        "missing_info", "First visit, details missing",
        "Income and county left out: Intake asks for them before any agent runs.",
        {"borrower": {"num_borrowers": 1, "credit_score": 705, "first_time_buyer": True, "current_state": "DC"},
         "finances": {"savings": 60000, "monthly_debts": []},
         "purchase": {"target_state": "VA", "property_type": "single_family",
                      "purchase_price": 450000, "down_payment": 45000}},
        [],
        {"approval": "green", "sustainability": "green"},
        intake={"finances": {"annual_income": 115000},
                "purchase": {"target_county_fips": "51013", "target_county_name": "Arlington County"}}),
])
DEFAULT_PERSONA = "montgomery"
