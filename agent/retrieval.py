"""Policy retrieval: chunking, embedding, and hybrid search.

Where things run:
- Embedding (text -> 384 numbers) runs on this Mac with fastembed, because the
  trial Snowflake account blocks Cortex embedding functions.
- Chunks and their vectors live in Snowflake (POLICY_CHUNKS), and the search
  itself is one SQL query in Snowflake.

Chunking is by policy section ("## POL-01.1 Duplicate charges"), one chunk per
section, with the section id and title inside the chunk text. Sections are
22-87 words (the indexer prints the actual counts): shorter than the spec's 200-400 target, but merging them would
mix unrelated rules in one chunk, which hurts both retrieval and citing.
"""
import json
import re
from functools import lru_cache
from pathlib import Path

MODEL_NAME = "BAAI/bge-small-en-v1.5"
DIMS = 384
CACHE_DIR = Path(__file__).resolve().parent.parent / ".cache" / "fastembed"
KEYWORD_WEIGHT = 0.15        # how much a title keyword match adds to the cosine score
MAX_K = 8

_SECTION = re.compile(r"^## (POL-\d{2}\.\d+) (.+)$", re.MULTILINE)
_STOP = {"the", "and", "for", "with", "that", "this", "from", "what", "when", "have", "has", "was", "were",
         "are", "not", "but", "can", "does", "should", "which", "into", "they", "them", "their", "there",
         "about", "after", "before", "been", "being", "will", "would", "dispute", "disputes", "policy", "rule",
         "rules", "customer", "cardholder", "card", "charge", "charges"}


def chunk_policy(doc_id: str, body_md: str) -> list[dict]:
    """Split one policy document into one chunk per '## POL-xx.y Title' section."""
    matches = list(_SECTION.finditer(body_md))
    chunks = []
    for i, m in enumerate(matches):
        end = matches[i + 1].start() if i + 1 < len(matches) else len(body_md)
        section_id, title = m.group(1), m.group(2).strip()
        body = body_md[m.end():end].strip()
        chunks.append({"section_id": section_id, "doc_id": doc_id, "title": title, "body": body,
                       "text": f"{section_id} {title}\n{body}",
                       "words": len(body.split())})
    return chunks


@lru_cache(maxsize=1)
def _model():
    from fastembed import TextEmbedding           # imported lazily: only retrieval needs it
    return TextEmbedding(MODEL_NAME, cache_dir=str(CACHE_DIR))


def embed_passages(texts: list[str]) -> list[list[float]]:
    return [v.tolist() for v in _model().passage_embed(texts)]


def embed_query(text: str) -> list[float]:
    return next(iter(_model().query_embed([text]))).tolist()


def keyword_terms(query: str, limit: int = 6) -> list[str]:
    """Content words from the query, cut to a stem so 'refunded' matches 'refund'."""
    words = re.findall(r"[a-z][a-z\-]{3,}", query.lower())
    terms = []
    for w in words:
        if w in _STOP:
            continue
        stem = w[:6] if len(w) > 6 else w
        if stem not in terms:
            terms.append(stem)
    return terms[:limit]


def search(conn, query: str, k: int = 3, mode: str = "hybrid") -> list[dict]:
    """Top-k policy sections for a question. mode: 'hybrid' (vector + title keywords) or 'vector'."""
    k = max(1, min(int(k), MAX_K))
    vec = json.dumps(embed_query(query))
    terms = keyword_terms(query) if mode == "hybrid" else []
    if terms:
        kw_sql = "(" + " + ".join(["IFF(TITLE ILIKE %s, 1, 0)"] * len(terms)) + f") / {len(terms)}"
        kw_params = [f"%{t}%" for t in terms]               # wildcards in the values, not the SQL
    else:
        kw_sql, kw_params = "0", []
    sql = f"""
        SELECT SECTION_ID, DOC_ID, TITLE, BODY,
               VECTOR_COSINE_SIMILARITY(EMBEDDING, PARSE_JSON(%s)::ARRAY::VECTOR(FLOAT, {DIMS})) AS VECTOR_SCORE,
               {kw_sql} AS KEYWORD_SCORE,
               VECTOR_SCORE + {KEYWORD_WEIGHT} * KEYWORD_SCORE AS SCORE
        FROM POLICY_CHUNKS
        ORDER BY SCORE DESC, SECTION_ID
        LIMIT {k}"""
    cur = conn.cursor()
    cur.execute(sql, [vec, *kw_params])
    cols = [c[0].lower() for c in cur.description]
    rows = [dict(zip(cols, r)) for r in cur.fetchall()]
    for r in rows:
        for s in ("vector_score", "keyword_score", "score"):
            r[s] = round(float(r[s]), 3)
    return rows
