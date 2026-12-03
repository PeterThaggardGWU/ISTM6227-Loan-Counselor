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


# Fixed assumptions for reproducible offline runs (tests/conftest.py and scripts/evaluate.py):
# stand-in specialists, no Claude, and round rates. Persona expectations are written for these.
OFFLINE_SETTINGS = {"LENDER_MATCH_URL": "", "RISK_URL": "", "POLICY_URL": "", "NAVIGATOR_LLM": "off",
                    "ASSUMED_RATE_PCT": 6.5, "PROPERTY_TAX_RATE_PCT": 1.0, "INSURANCE_RATE_PCT": 0.5,
                    "INSURANCE_RATE_CONDO_PCT": 0.15, "MI_RATE_PCT": None}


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
    _persona(
        "co_borrowers", "Two buyers in Arlington",
        "Two people on the loan: Intake confirms the income and debts are combined, then both signals.",
        {"borrower": {"num_borrowers": 2, "credit_score": 745, "first_time_buyer": True, "current_state": "VA"},
         "finances": {"annual_income": 185000, "savings": 130000,
                      "monthly_debts": [{"name": "student loans", "monthly_payment": 600, "balance": 45000},
                                        {"name": "car loan", "monthly_payment": 420, "balance": 14000}]},
         "purchase": {"target_state": "VA", "target_county_fips": "51013", "target_county_name": "Arlington County",
                      "property_type": "townhouse_pud", "purchase_price": 720000, "down_payment": 108000,
                      "hoa_monthly": 120}},
        [{"action": "what_if", "label": "Car loan paid off", "changes": {"finances.remove_debt": "car loan"}}],
        {"approval": "green", "sustainability": "green"},
        intake={"confirm": {"combined_finances": True}}),
    _persona(
        "alexandria_condo_20", "Alexandria condo, 20% down",
        "20% down on a condo: no mortgage insurance, but condo dues still count toward debt-to-income.",
        {"borrower": {"num_borrowers": 1, "credit_score": 760, "first_time_buyer": True, "current_state": "VA"},
         "finances": {"annual_income": 130000, "savings": 95000, "monthly_debts": []},
         "purchase": {"target_state": "VA", "target_county_fips": "51510", "target_county_name": "Alexandria city",
                      "property_type": "condo", "purchase_price": 380000, "down_payment": 76000,
                      "hoa_monthly": 520}},
        [{"action": "what_if", "label": "A condo with $300 dues", "changes": {"purchase.hoa_monthly": 300}}],
        {"approval": "green", "sustainability": "green"}),
    _persona(
        "frederick_3_down", "Frederick, 3% down",
        "The smallest conventional down payment: loan-to-value 97% and the mortgage insurance that comes with it.",
        {"borrower": {"num_borrowers": 1, "credit_score": 700, "first_time_buyer": True, "current_state": "MD"},
         "finances": {"annual_income": 92000, "savings": 22000,
                      "monthly_debts": [{"name": "student loan", "monthly_payment": 280, "balance": 26000}]},
         "purchase": {"target_state": "MD", "target_county_fips": "24021", "target_county_name": "Frederick County",
                      "property_type": "single_family", "purchase_price": 330000, "down_payment": 9900}},
        [{"action": "what_if", "label": "10% down", "changes": {"purchase.down_payment": 33000,
                                                                "finances.savings": 45000}}],
        {"approval": "green", "sustainability": "yellow"}),
    _persona(
        "prince_william_fair_credit", "Prince William, fair credit",
        "A credit score in the 600s with otherwise ordinary numbers: what a higher score would change.",
        {"borrower": {"num_borrowers": 1, "credit_score": 655, "first_time_buyer": True, "current_state": "VA"},
         "finances": {"annual_income": 105000, "savings": 55000,
                      "monthly_debts": [{"name": "car loan", "monthly_payment": 380, "balance": 11000}]},
         "purchase": {"target_state": "VA", "target_county_fips": "51153",
                      "target_county_name": "Prince William County", "property_type": "townhouse_pud",
                      "purchase_price": 400000, "down_payment": 40000, "hoa_monthly": 110}},
        [{"action": "what_if", "label": "Credit score 720", "changes": {"borrower.credit_score": 720}}],
        {"approval": "green", "sustainability": "yellow"}),
])
DEFAULT_PERSONA = "montgomery"
