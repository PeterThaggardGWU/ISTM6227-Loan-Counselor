from policyrag.extract import Topic, _drop_introduction, _flow, chunk_topic
from policyrag.text import excerpt, expand_query, normalize, tokenize


def test_tokenize_splits_hyphens_drops_stopwords_and_stems():
    assert tokenize("The Debt-to-Income ratios of borrowers") == ["debt", "income", "ratio", "borrower"]


def test_normalize_splits_ligatures_and_quotes():
    assert normalize("ﬁnal lender’s\r\nline") == "final lender's\nline"


def test_glossary_adds_guide_wording_and_keeps_the_question():
    q = expand_query("Can I get rid of PMI?")
    assert q.startswith("Can I get rid of PMI?") and "mortgage insurance" in q and "termination" in q
    assert expand_query("maximum DTI").endswith("debt-to-income ratio")
    assert expand_query("nothing to add here") == "nothing to add here"


def test_excerpt_is_verbatim_bounded_and_skips_headings():
    text = ("Maximum DTI Ratios\nFor manual loans the maximum DTI ratio is 36%. Unrelated sentence about appraisals. "
            "For DU loans the maximum DTI ratio is 50%.\nAnother Heading")
    out = excerpt(text, set(tokenize("maximum DTI ratio")), limit=600)
    assert out.startswith("For manual loans") and out.endswith("is 50%.")
    assert "Heading" not in out and len(out) <= 600
    short = excerpt(text, set(tokenize("maximum DTI ratio")), limit=60)
    assert short == "For manual loans the maximum DTI ratio is 36%."


def test_excerpt_cuts_a_long_sentence_at_a_word():
    out = excerpt("word " * 300 + "end.", {"word"}, limit=100)
    assert len(out) <= 100 and out.endswith("…") and not out.endswith(" …")


def test_flow_joins_wrapped_lines_but_keeps_headings():
    wrapped = "x" * 70
    lines = [(1, "General Requirements"), (1, f"Lenders must obtain {wrapped}"), (1, "insurance for the loan."),
             (2, "Second paragraph starts here."), (2, "• a bullet")]
    assert [p for _, p in _flow(lines)] == [
        "General Requirements", f"Lenders must obtain {wrapped} insurance for the loan.",
        "Second paragraph starts here.", "• a bullet"]


def test_a_repeated_line_is_a_heading_however_long():
    long_heading = "Borrower-Initiated Termination of Conventional Mortgage Insurance Based on Value"
    lines = [(1, long_heading), (1, "Some intro line that is long enough to have wrapped onto the next one ok"),
             (1, long_heading), (1, "The body sentence.")]
    assert [p for _, p in _flow(lines)][2:] == [long_heading, "The body sentence."]


def test_introduction_boilerplate_is_dropped():
    lines = [(1, "Introduction"), (1, "This topic contains information on reserves, including:"),
             (1, "What Are Reserves?"), (1, "Sources"), (1, "What Are Reserves?"), (1, "Reserves are assets."),
             (2, "Sources"), (2, "Cash counts.")]
    assert [l for _, l in _drop_introduction(lines)] == ["What Are Reserves?", "Reserves are assets.", "Sources", "Cash counts."]
    real = [(1, "Introduction"), (1, "This topic contains information on farm income."), (1, "Body.")]
    assert [l for _, l in _drop_introduction(real)] == ["This topic contains information on farm income.", "Body."]


def test_chunks_carry_ids_pages_and_respect_the_target_size():
    para = "This sentence is about mortgage insurance coverage. " * 8   # ~400 chars
    topic = Topic("B7-1-02", "Mortgage Insurance Coverage Requirements", "2025-01-01", 10,
                  [(10, para.strip()), (10, para.strip()), (11, para.strip()), (12, para.strip())])
    chunks = chunk_topic(topic, "selling", "Fannie Mae Selling Guide")
    assert [c.id for c in chunks] == [f"selling:B7-1-02#{i}" for i in range(len(chunks))]
    assert len(chunks) >= 2 and chunks[0].page == 10 and chunks[-1].page >= 11
    assert all(len(c.text) <= 1600 for c in chunks)
    assert chunks[0].indexed_text().startswith("B7-1-02 Mortgage Insurance Coverage Requirements\n")
