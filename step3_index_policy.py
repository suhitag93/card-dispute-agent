"""Step 3a: chunk the policy documents by section, embed them, store them in Snowflake.

Reads POLICY_DOCS from Snowflake (the source of truth), so rerun this whenever
the policies change.  Usage:  .venv/bin/python step3_index_policy.py
"""
import json
import warnings

warnings.filterwarnings("ignore", category=FutureWarning)

from agent.retrieval import DIMS, MODEL_NAME, chunk_policy, embed_passages   # noqa: E402
from db import get_connection                                                 # noqa: E402

DDL = f"""
CREATE OR REPLACE TABLE POLICY_CHUNKS (
    SECTION_ID  VARCHAR PRIMARY KEY,   -- e.g. POL-04.2, what the agent cites
    DOC_ID      VARCHAR,
    TITLE       VARCHAR,
    BODY        VARCHAR,
    CHUNK_TEXT  VARCHAR,               -- id + title + body: what was embedded
    WORDS       NUMBER,
    EMBED_MODEL VARCHAR,
    EMBEDDING   VECTOR(FLOAT, {DIMS})
)"""


def main():
    conn = get_connection()
    cur = conn.cursor()
    docs = cur.execute("SELECT DOC_ID, BODY_MD FROM POLICY_DOCS ORDER BY DOC_ID").fetchall()
    chunks = [c for doc_id, body in docs for c in chunk_policy(doc_id, body)]
    vectors = embed_passages([c["text"] for c in chunks])

    cur.execute(DDL)
    for c, v in zip(chunks, vectors):
        cur.execute(
            "INSERT INTO POLICY_CHUNKS SELECT %s, %s, %s, %s, %s, %s, %s, "
            f"PARSE_JSON(%s)::ARRAY::VECTOR(FLOAT, {DIMS})",
            (c["section_id"], c["doc_id"], c["title"], c["body"], c["text"], c["words"], MODEL_NAME, json.dumps(v)))

    words = [c["words"] for c in chunks]
    print(f"{len(docs)} documents -> {len(chunks)} chunks (one per section), "
          f"{min(words)}-{max(words)} words each, {DIMS}-dim vectors from {MODEL_NAME}")
    for c in chunks:
        print(f"  {c['section_id']:<9} {c['words']:>3}w  {c['title']}")
    n = cur.execute("SELECT COUNT(*) FROM POLICY_CHUNKS").fetchone()[0]
    print(f"POLICY_CHUNKS rows in Snowflake: {n}")


if __name__ == "__main__":
    main()
