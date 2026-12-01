"""Estimated borrower-paid mortgage insurance (MI) for a conventional loan.

Rates come from one published rate card, so they are ESTIMATES: actual premiums vary
by insurer, change over time, and are now often risk-priced by each insurer's engine.

Source: MGIC "BPMI Borrower-Paid Monthly Premiums", card 71-61284 (Washington),
effective 2018-06-04: amortization term > 20 years, non-refundable, fixed payments
for >= 5 years, at Fannie Mae/Freddie Mac standard coverage (35% / 30% / 25% / 12%).
https://www.mgic.com/-/media/mi/rates/rate-cards/71-61284_bpmi_monthly_july-2019_wa.pdf

The range agrees with current averages: 0.46% (760+) to 1.50% (620-639) of the loan
per year (Urban Institute Housing Finance Policy Center, as cited by NerdWallet).
"""
from __future__ import annotations

from typing import Optional

SOURCE = "estimate from typical mortgage insurance prices for your loan-to-value and credit score"   # full citation above

# Lower bound of each credit-score column: 760+, 740-759, ..., 620-639
SCORE_BANDS = (760, 740, 720, 700, 680, 660, 640, 620)

# Annual rate, % of the loan amount, by LTV band (upper bound) and score column
GRID: dict[int, tuple[float, ...]] = {
    97: (0.55, 0.67, 0.84, 0.96, 1.17, 1.50, 1.60, 1.80),   # 95.01-97%, 35% coverage
    95: (0.37, 0.52, 0.65, 0.76, 0.94, 1.25, 1.29, 1.37),   # 90.01-95%, 30% coverage
    90: (0.27, 0.37, 0.45, 0.54, 0.64, 0.88, 0.89, 0.92),   # 85.01-90%, 25% coverage
    85: (0.18, 0.19, 0.22, 0.24, 0.27, 0.37, 0.39, 0.42),   # 80.01-85%, 12% coverage
}
# Premium adjustment for 3- to 4-unit properties, same columns
THREE_FOUR_UNITS = (0.34, 0.38, 0.38, 0.47, 0.50, 0.57, 0.65, 0.75)
MINIMUM_RATE = 0.15


def annual_rate_pct(ltv_pct: float, credit_score: Optional[int], units: int = 1,
                    term_months: int = 360) -> tuple[float, list[str]]:
    """Annual MI rate (% of the loan) and any notes about how it was estimated."""
    notes: list[str] = []
    if ltv_pct <= 80:
        return 0.0, notes

    if ltv_pct > 97:
        notes.append("LTV above 97% is beyond the rate card; the 95.01-97% rate was used.")
    row = GRID[97 if ltv_pct > 95 else 95 if ltv_pct > 90 else 90 if ltv_pct > 85 else 85]

    if credit_score is None:
        col = len(SCORE_BANDS) - 1
        notes.append("No credit score yet; mortgage insurance was estimated at the highest (620-639) rate.")
    else:
        col = next((i for i, lo in enumerate(SCORE_BANDS) if credit_score >= lo), len(SCORE_BANDS) - 1)
        if credit_score < 620:
            notes.append("Credit scores below 620 are generally not eligible for a conventional loan; "
                         "mortgage insurance was estimated at the 620-639 rate.")
    if term_months <= 240:
        notes.append("Rates for terms of 20 years or less are usually lower; the 30-year rate was used.")

    rate = row[col] + (THREE_FOUR_UNITS[col] if units >= 3 else 0.0)
    return max(rate, MINIMUM_RATE), notes
