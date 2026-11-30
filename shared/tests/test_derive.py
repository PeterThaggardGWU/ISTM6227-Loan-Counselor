import pytest

from mrn_shared import Assumptions, BorrowerProfile, apply_changes, derive, monthly_payment
from mrn_shared import mortgage_insurance as mi
from mrn_shared import property_tax

PROFILE = BorrowerProfile.model_validate({
    "borrower": {"credit_score": 720},
    "finances": {"annual_income": 120000, "savings": 100000,
                 "monthly_debts": [{"name": "car loan", "monthly_payment": 500}]},
    "purchase": {"target_state": "VA", "target_county_fips": "51107", "purchase_price": 400000,
                 "down_payment": 40000, "hoa_monthly": 100, "property_type": "townhouse"},
})
FULL = Assumptions(interest_rate_pct=7.0, property_tax_rate_pct=1.2, insurance_rate_pct=0.4,
                   insurance_rate_condo_pct=0.1, mi_rate_pct=0.6)
TABLE = {
    "51107": {"fips": "51107", "name": "Loudoun County, Virginia", "rate_pct": "0.85"},
    "51": {"fips": "51", "name": "Virginia", "rate_pct": "0.80"},
}


@pytest.fixture(autouse=True)
def no_tax_table(monkeypatch):
    """Tests control the tax table; by default it is empty (fallback rate applies)."""
    monkeypatch.setattr(property_tax, "_table", lambda: {})


def use_table(monkeypatch):
    monkeypatch.setattr(property_tax, "_table", lambda: TABLE)


# ── payment and DTI ──
def test_back_end_dti_includes_every_payment_part_and_other_debts():
    d = derive(PROFILE, FULL)
    pi = monthly_payment(360000, 7.0, 360)
    housing = pi + 400000 * 0.012 / 12 + 400000 * 0.004 / 12 + 360000 * 0.006 / 12 + 100
    assert d.est_housing_payment == pytest.approx(housing, abs=0.01)
    assert d.front_end_dti_pct == round(100 * housing / 10000, 1)
    assert d.dti_pct == round(100 * (housing + 500) / 10000, 1)
    assert d.payment_not_included == []


def test_no_mortgage_insurance_at_20_percent_down():
    d = derive(apply_changes(PROFILE, {"purchase.down_payment": 80000}), FULL)
    assert d.ltv_pct == 80.0 and d.est_mortgage_insurance == 0.0
    assert "not needed" in d.payment_sources["mortgage_insurance"]


def test_missing_assumptions_are_reported_and_no_dti_without_a_rate():
    d = derive(PROFILE, Assumptions(interest_rate_pct=7.0))
    assert set(d.payment_not_included) == {"property tax", "homeowner's insurance"}
    assert derive(PROFILE).dti_pct is None


def test_property_type_codes_and_cltv():
    assert derive(PROFILE, FULL).fannie_property_type == "PU"
    assert derive(PROFILE, FULL).notes                      # ownership unknown -> assumption noted
    condo_th = apply_changes(PROFILE, {"purchase.property_type": "townhouse_condo"})
    assert derive(condo_th, FULL).fannie_property_type == "CO"
    pud_th = apply_changes(PROFILE, {"purchase.property_type": "townhouse_pud"})
    assert derive(pud_th, FULL).fannie_property_type == "PU" and not derive(pud_th, FULL).notes
    sf = apply_changes(PROFILE, {"purchase.property_type": "single_family", "purchase.second_loan_amount": 20000})
    d = derive(sf, FULL)
    assert d.fannie_property_type == "SF" and d.cltv_pct == 95.0 and d.ltv_pct == 90.0


# ── property tax ──
def test_county_rate_beats_the_fallback(monkeypatch):
    use_table(monkeypatch)
    d = derive(PROFILE, FULL)
    assert d.est_property_tax == pytest.approx(400000 * 0.0085 / 12, abs=0.01)
    assert "Loudoun County" in d.payment_sources["property_tax"]


def test_state_rate_when_the_county_is_unknown(monkeypatch):
    use_table(monkeypatch)
    d = derive(apply_changes(PROFILE, {"purchase.target_county_fips": None}), FULL)
    assert d.est_property_tax == pytest.approx(400000 * 0.008 / 12, abs=0.01)
    assert "Virginia state average" in d.payment_sources["property_tax"]


def test_listing_tax_and_insurance_quote_beat_every_estimate(monkeypatch):
    use_table(monkeypatch)
    prof = apply_changes(PROFILE, {"purchase.annual_property_tax": 6000, "purchase.annual_insurance": 1800})
    d = derive(prof, FULL)
    assert d.est_property_tax == 500.0 and d.est_insurance == 150.0
    assert d.payment_sources["property_tax"] == "your listing" and d.payment_sources["insurance"] == "your quote"
    assert d.estimated_parts_monthly == d.est_mortgage_insurance     # only MI is still an estimate


def test_condo_uses_the_condo_insurance_rate():
    condo = apply_changes(PROFILE, {"purchase.property_type": "condo"})
    d = derive(condo, FULL)
    assert d.est_insurance == pytest.approx(400000 * 0.001 / 12, abs=0.01)
    assert "condo" in d.payment_sources["insurance"]


# ── mortgage insurance grid ──
def test_mi_grid_values_and_bands():
    assert mi.annual_rate_pct(80, 700)[0] == 0.0
    assert mi.annual_rate_pct(85, 800)[0] == 0.18            # 80.01-85, 760+
    assert mi.annual_rate_pct(90, 725)[0] == 0.45            # 85.01-90, 720-739
    assert mi.annual_rate_pct(95, 630)[0] == 1.37            # 90.01-95, 620-639
    assert mi.annual_rate_pct(97, 760)[0] == 0.55            # 95.01-97, 760+
    assert mi.annual_rate_pct(90, 725, units=3)[0] == pytest.approx(0.45 + 0.38)


def test_mi_notes_for_edge_cases():
    assert mi.annual_rate_pct(98, 700)[1]                    # beyond the card
    rate, notes = mi.annual_rate_pct(90, None)
    assert rate == 0.92 and notes                            # no score -> highest rate, noted
    assert mi.annual_rate_pct(90, 600)[1]                    # below 620


def test_better_credit_lowers_mi_and_dti_when_no_override():
    a = FULL.model_copy(update={"mi_rate_pct": None})
    low = derive(apply_changes(PROFILE, {"borrower.credit_score": 640}), a)
    high = derive(apply_changes(PROFILE, {"borrower.credit_score": 780}), a)
    assert high.est_mortgage_insurance < low.est_mortgage_insurance and high.dti_pct < low.dti_pct
