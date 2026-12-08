import json

import pytest

from conftest import CHUNKS, FakeEmbedder
from policyrag.store import Manifest, PolicyIndex, save


def ids(hits):
    return [h.chunk.section_id for h in hits]


def test_bm25_finds_the_topic_by_its_words(bm25_index):
    assert bm25_index.mode == "bm25" and "without embeddings" in bm25_index.mode_reason
    assert ids(bm25_index.search("maximum debt-to-income ratio", k=1)) == ["B3-6-02"]
    assert ids(bm25_index.search("homeownership education first-time homebuyers", k=1)) == ["B2-2-06"]


def test_glossary_lets_bm25_answer_an_acronym(bm25_index):
    assert "B-8.1-04" in ids(bm25_index.search("when can I get rid of PMI", k=2))
    assert ids(bm25_index.search("get rid of PMI", k=2, expand=False)) == []   # the guides never say PMI


def test_a_topic_id_in_the_query_comes_first(hybrid_index):
    assert ids(hybrid_index.search("what does B3-4.3-04 say", k=1)) == ["B3-4.3-04"]


def test_source_and_section_filters(bm25_index):
    hits = bm25_index.search("mortgage insurance termination", k=5, sources=["selling"])
    assert hits and all(h.chunk.source_id == "selling" for h in hits)
    assert ids(bm25_index.search("mortgage insurance", k=5, sections=["B7-1-02"])) == ["B7-1-02"]


def test_one_passage_per_topic(bm25_index):
    got = ids(bm25_index.search("mortgage insurance", k=10))
    assert len(got) == len(set(got))


def test_hybrid_fuses_both_rankings(hybrid_index):
    assert hybrid_index.mode == "hybrid"
    hits = hybrid_index.search("forbearance plan hardship", k=3)
    assert hits[0].chunk.section_id == "D2-3.2-01"
    assert hits[0].bm25_rank == 1 and hits[0].dense_rank is not None
    # dense alone catches a synonym BM25 can't ("parent" ~ "relative" in the fake model)
    assert "B3-4.3-04" in ids(hybrid_index.search("parent", k=2, mode="dense"))
    assert ids(hybrid_index.search("parent", k=2, mode="bm25")) == []


def test_search_is_deterministic(hybrid_index):
    q = "mortgage insurance coverage LTV"
    assert [(h.chunk.id, h.score) for h in hybrid_index.search(q)] == [(h.chunk.id, h.score) for h in hybrid_index.search(q)]


def test_wrong_or_missing_model_falls_back_to_bm25(hybrid_dir):
    assert PolicyIndex.load(hybrid_dir).mode == "bm25"                    # no model installed
    other = FakeEmbedder()
    other.model_name = "some/other-model"
    ix = PolicyIndex.load(hybrid_dir, other)
    assert ix.mode == "bm25" and "rebuild the index" in ix.mode_reason
    with pytest.raises(ValueError):
        ix.search("anything", mode="dense")


def test_saved_files_are_portable_and_byte_stable(tmp_path, hybrid_dir):
    m = json.loads((hybrid_dir / "manifest.json").read_text())
    assert m["chunks"] == len(CHUNKS)
    text = json.dumps(m)
    assert "/home/" not in text and "/Users/" not in text and ":\\" not in text     # no absolute paths written
    assert all("/" not in s["file"] and "\\" not in s["file"] for s in m["sources"])
    a, b = tmp_path / "a", tmp_path / "b"
    for d in (a, b):
        save(d, CHUNKS, None, Manifest(**{**m, "embedding": None}))
    assert (a / "chunks.jsonl.gz").read_bytes() == (b / "chunks.jsonl.gz").read_bytes()
    assert not (a / "vectors.npy").exists()


def test_an_index_in_another_format_is_refused(tmp_path, bm25_dir):
    m = json.loads((bm25_dir / "manifest.json").read_text())
    save(tmp_path, CHUNKS, None, Manifest(**{**m, "format": 999}))
    with pytest.raises(ValueError, match="Rebuild"):
        PolicyIndex.load(tmp_path)
