| # | Severity (high/medium/low) | File:line | Finding | Suggested fix |
|---|---|---|---|---|
| 1 | medium | [reviews/step3_smoke.txt](/Users/suhitagoswami/Card%20Dispute%20agent/reviews/step3_smoke.txt:35), [data/golden_labels.csv](/Users/suhitagoswami/Card%20Dispute%20agent/data/golden_labels.csv:6) | D1005’s generated message says the order never arrived, but its golden scenario says `already_refunded`. The smoke run’s “yes” transaction/action checks do not establish that its dispute type matches the data. | Reconcile the dispute text, transaction/credit data, and golden scenario before using this case to judge the run. |
| 2 | medium | [data/golden_labels.csv](/Users/suhitagoswami/Card%20Dispute%20agent/data/golden_labels.csv:15) | D1014 is labeled `incorrect_amount` with policy sections for incorrect amounts, but its notes describe four similar charges and no amount to identify one. That conflicts with the case description and can distort the customer-message retrieval eval’s expected sections. | Correct the type and expected sections to match the generated case, or revise the case data to match the label. |
| 3 | medium | [agent/loop.py](/Users/suhitagoswami/Card%20Dispute%20agent/agent/loop.py:89) | The citation check accepts an empty citation list and any section returned by any search in the run. It does not ensure that the agent cited a section or that the cited section supports its rationale. D1014’s smoke result illustrates the gap: it cites sections, but none match its golden policy sections. | Require at least one citation when policy was used, and check citations against the sections relevant to the decision. Treat failed validation as a non-completed result. |
| 4 | low | [agent/retrieval.py](/Users/suhitagoswami/Card%20Dispute%20agent/agent/retrieval.py:9) | The chunking docstring says sections are 60–130 words, while the smoke result reports 22–87 words. The indexing script reports actual counts, but this stale range misdescribes the indexed corpus. | Update the docstring to describe the measured range or compute it from the current policy files. |

### Looks good

- SQL injection: `k` is converted to an integer and clamped to 1–8 before interpolation; query and keyword values are bound parameters. Keyword terms are also restricted by the token regex. I found no query/keyword injection path in Step 3 retrieval.
- Hybrid scoring is deterministic: cosine similarity plus a bounded title-match fraction weighted by 0.15, with `SECTION_ID` as a stable tie-breaker. Vector-only mode sets the keyword contribution to zero.
- The retrieval eval uses the 45 `dev` dispute messages and excludes holdout disputes. Each mode gets the same questions and `k=3`, so the vector/hybrid comparison is matched. The hand-written agent-style questions are useful smoke cases, though they should not be treated as an independent holdout.
- Chunking preserves the section ID and title in the embedded text and ends each chunk at the next recognized policy section. The local FastEmbed deviation is consistent with the spec’s stated account limitation.
- The Step 3-specific SQL uses bound values for inserted policy data and the search query. I did not inspect `.env` or `keys/`.
---
### Architect triage (Claude)
| # | Decision | Reason / what was done |
|---|---|---|
| 1 | Rejected | By design: SCENARIO is what makes a case tricky, EXPECTED_TYPE is what the customer claims. D1005 is a not_received claim whose merchant already refunded (expected_type=not_received, recommendation close_already_credited, POL-03.3). The agent cited POL-03.3. |
| 2 | Rejected | POL-01.2 explicitly covers it: "If the cardholder does not give the agreed amount, or more than one charge could be the one they mean, request the missing information." Label stands; the agent's POL-01.5 citation is a judgment miss to track in Step 6. |
| 3 | Fixed (part) / deferred | A completed run must now cite at least one section that search_policy returned (tested: empty and made-up ids -> bad_citation). Whether a citation supports the decision is the Step 5 Haiku judge's "grounded" score. |
| 4 | Fixed | Docstring now says 22-87 words. |
