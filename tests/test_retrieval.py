"""Offline tests for chunking and keyword extraction (no Snowflake, no model)."""
from pathlib import Path

from agent.retrieval import chunk_policy, keyword_terms

POLICIES = Path(__file__).resolve().parent.parent / "policies"


def test_every_section_becomes_one_chunk_with_its_title():
    total = 0
    for f in sorted(POLICIES.glob("POL-*.md")):
        body = f.read_text()
        chunks = chunk_policy(f.stem.split("_")[0], body)
        assert len(chunks) == body.count("\n## POL-")
        for c in chunks:
            assert c["text"].startswith(f"{c['section_id']} {c['title']}\n")   # title kept inside the chunk
            assert c["section_id"].startswith(c["doc_id"])
            assert "## " not in c["body"]                                     # no bleed into the next section
        total += len(chunks)
    assert total == 22


def test_chunk_boundaries():
    doc = "# T\n\n## POL-09.1 First\nalpha beta\n\n## POL-09.2 Second\ngamma\n"
    a, b = chunk_policy("POL-09", doc)
    assert (a["section_id"], a["title"], a["body"]) == ("POL-09.1", "First", "alpha beta")
    assert (b["section_id"], b["body"]) == ("POL-09.2", "gamma")


def test_keyword_terms_drop_stopwords_and_stem():
    assert keyword_terms("Was the charge already refunded by the merchant?") == ["alread", "refund", "mercha"]
    assert keyword_terms("ignore") == ["ignore"]
    assert len(keyword_terms("a " * 50 + "duplicate fraud window limit amount late filing denial")) == 6
