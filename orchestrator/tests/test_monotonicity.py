"""Better finances never mean a worse result, for every complete demo persona (stand-ins).

With the real services: LENDER_MATCH_URL=http://localhost:8000 RISK_URL=http://localhost:8001 \\
    RUN_LIVE_MODELS=1 python -m pytest tests/test_monotonicity.py
"""
import copy
import os

import pytest
from sample_profiles import PERSONAS

from mrn_shared import BorrowerProfile
from navigator import config
from navigator.monotonicity import check, improvements

COMPLETE = [n for n, p in PERSONAS.items() if n != "missing_info"]


def profile(name):
    return BorrowerProfile.model_validate(copy.deepcopy(PERSONAS[name]["profile"]))


@pytest.mark.parametrize("name", COMPLETE)
def test_better_finances_never_score_worse_with_stand_ins(name):
    findings = check(profile(name))
    assert len(findings) >= 3
    assert [(f.improvement, f.worse) for f in findings if not f.ok] == []


def test_each_improvement_changes_one_thing():
    names = [n for n, _ in improvements(profile("montgomery"))]
    assert names == ["10% more income", "car loan paid off", "5% more down", "credit score +40"]


def test_a_model_that_punishes_better_finances_is_caught(monkeypatch):
    """The check itself works: a fake Risk that gets worse with more income is flagged."""
    import navigator.monotonicity as m
    real = m.risk

    def contrary(state):
        out = real(state)
        if state["scenario"]["label"] == "10% more income":
            out["risk"] = {**out["risk"], "tier": "elevated"}
        return out

    monkeypatch.setattr(m, "risk", contrary)
    bad = [f for f in check(profile("strong")) if not f.ok]
    assert [f.improvement for f in bad] == ["10% more income"]
    assert any("risk tier" in w for w in bad[0].worse)


@pytest.mark.skipif(not os.environ.get("RUN_LIVE_MODELS"), reason="set RUN_LIVE_MODELS=1 with both services up")
@pytest.mark.parametrize("name", COMPLETE)
def test_better_finances_never_score_worse_with_the_real_models(name, monkeypatch):
    monkeypatch.setattr(config, "LENDER_MATCH_URL", os.environ.get("LENDER_MATCH_URL", "http://localhost:8000"))
    monkeypatch.setattr(config, "RISK_URL", os.environ.get("RISK_URL", "http://localhost:8001"))
    findings = check(profile(name))
    assert [(f.improvement, f.worse) for f in findings if not f.ok] == []
