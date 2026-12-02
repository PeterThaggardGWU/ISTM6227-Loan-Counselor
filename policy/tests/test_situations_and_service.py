"""Case rules -> citations, and the HTTP service, on the fixture index."""
import importlib
import json
import os
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from policyrag.situations import FHA_NOTE, MAX_CITATIONS, RULES, Situation, cite
from policyrag.text import span

MONTGOMERY = dict(property_type="townhouse_pud", fannie_property_type="PU", ltv_pct=85.0, cltv_pct=85.0,
                  dti_pct=43.5, first_time_buyer=True, purchase_price=550000, cash_after_down_payment=60000)
DC_CONDO = dict(property_type="condo", fannie_property_type="CO", ltv_pct=95.0, cltv_pct=95.0, dti_pct=48.0,
                first_time_buyer=True, purchase_price=400000, cash_after_down_payment=4000)


def sections(result):
    return [c.section_id for c in result.citations]


def test_montgomery_gets_mortgage_insurance_pud_education_and_when_mi_ends(bm25_index):
    r = cite(bm25_index, Situation(**MONTGOMERY))
    assert r.rules_matched == ["mortgage_insurance", "pud_project", "homebuyer_education", "mortgage_insurance_ends"]
    assert sections(r)[0] in ("B7-1-01", "B7-1-02")
    assert sections(r)[1:] == ["B4-2.3-01", "B2-2-06", "B-8.1-04"]
    mi = r.citations[0]
    assert mi.source == "Fannie Mae Selling Guide" and mi.section.startswith(f"{mi.section_id}, ")
    assert r.citations[-1].source == "Fannie Mae Servicing Guide"


def test_condo_gets_a_project_passage_and_at_most_five(hybrid_index):
    r = cite(hybrid_index, Situation(**DC_CONDO))
    assert "condo_project" in r.rules_matched and "B4-2.1-01" in sections(r)
    assert len(r.citations) == MAX_CITATIONS and len(set(sections(r))) == MAX_CITATIONS
    assert "max_dti" in [c.rule for c in r.citations]


def test_lower_priority_rules_fill_in_when_fewer_apply(bm25_index):
    r = cite(bm25_index, Situation(**{**DC_CONDO, "ltv_pct": 80.0, "cltv_pct": 90.0, "first_time_buyer": False}))
    assert [c.rule for c in r.citations] == ["condo_project", "max_dti", "reserves", "subordinate_financing",
                                             "hardship_options"]


def test_excerpts_are_verbatim_and_short(bm25_index):
    from conftest import CHUNKS
    texts = {c.section_id: " ".join(c.text.split()) for c in CHUNKS}
    for c in cite(bm25_index, Situation(**DC_CONDO)).citations:
        assert len(c.excerpt) <= 600 and c.excerpt.rstrip("…") in texts[c.section_id]


def test_fha_cites_nothing_and_says_why(bm25_index):
    r = cite(bm25_index, Situation(**{**MONTGOMERY, "loan_type": "fha"}))
    assert r.citations == [] and r.note == FHA_NOTE


def test_a_renumbered_topic_falls_back_to_searching_the_whole_guide(bm25_index, monkeypatch):
    from policyrag import situations
    rule = situations.RULES[0]
    moved = situations.Rule(rule.id, rule.why, rule.when, rule.query, ("B9-9-99",))
    monkeypatch.setattr(situations, "RULES", (moved,))
    c = cite(bm25_index, Situation(**MONTGOMERY)).citations[0]
    assert not c.scoped and c.section_id in ("B7-1-01", "B7-1-02")


@pytest.fixture
def client(hybrid_dir, tmp_path, monkeypatch):
    monkeypatch.setenv("POLICY_INDEX", str(hybrid_dir))
    monkeypatch.setenv("POLICY_MODELS", str(tmp_path / "no-models"))   # keep the real model out of tests
    from policyrag import embed
    importlib.reload(embed)
    import main
    importlib.reload(main)
    return TestClient(main.app)


def test_health_reports_sources_and_mode(client):
    h = client.get("/health").json()
    assert h["status"] == "ok" and h["mode"] == "bm25" and "fetch_model.py" in h["mode_reason"]
    assert [s["id"] for s in h["sources"]] == ["selling", "servicing"] and h["chunks"] == 12


def test_cite_endpoint(client):
    r = client.post("/cite", json=MONTGOMERY)
    assert r.status_code == 200
    body = r.json()
    assert [c["section_id"] for c in body["citations"]][1:] == ["B4-2.3-01", "B2-2-06", "B-8.1-04"]
    assert client.post("/cite", json={"ltv_pct": 85}).status_code == 422        # purchase_price missing


def test_search_endpoint(client):
    hits = client.post("/search", json={"query": "can I get rid of PMI", "k": 3}).json()
    assert hits[0]["section_id"] == "B-8.1-04" and hits[0]["source"] == "Fannie Mae Servicing Guide"


# ── Opt-in: the real index (policy/index) and model (policy/models) ──────────

REAL = Path(__file__).resolve().parent.parent / "index"


@pytest.mark.skipif(not os.environ.get("RUN_POLICY_INDEX"), reason="set RUN_POLICY_INDEX=1 to test the built index")
def test_real_index_cites_the_expected_topics():
    from policyrag import embed
    from policyrag.store import PolicyIndex
    emb, _ = embed.load()
    ix = PolicyIndex.load(REAL, emb)
    assert sections(cite(ix, Situation(**MONTGOMERY)))[1:] == ["B4-2.3-01", "B2-2-06", "B-8.1-04"]
    condo = cite(ix, Situation(**DC_CONDO))
    assert {"B3-6-02", "B2-2-06"} <= set(sections(condo))
    assert any(c.rule == "condo_project" and c.section_id.startswith("B4-2.") for c in condo.citations)
    for rule in RULES:            # every anchored passage still exists in this edition of the guides
        chunks = [c for c in ix.chunks if c.section_id in rule.sections and c.source_id == rule.source]
        assert any(span(c.text, *rule.anchor) for c in chunks), f"{rule.id}: anchor not found; update it"
    gold = [json.loads(l) for l in (REAL.parent / "eval" / "gold.jsonl").read_text().splitlines() if l.strip()]
    hit5 = sum(any(h.chunk.section_id in g["expect"] for h in ix.search(g["q"])) for g in gold) / len(gold)
    assert hit5 >= 0.8
