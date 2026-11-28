| # | Severity (high/medium/low) | File:line | Finding | Suggested fix |
|---|---|---|---|---|
| 1 | medium | [step5_run_evals.py:176-189](/Users/suhitagoswami/Card%20Dispute%20agent/step5_run_evals.py:176) | The holdout guard checks `args.split` before loading a prior run. `--rescore <holdout_eval_run_id>` with the default `--split dev` therefore bypasses `--confirm-holdout`; the rescore then uses the holdout split from the database. | After loading the prior run, enforce confirmation against its stored split. Also reject mixed or inconsistent splits in the prior results. |
| 2 | medium | [step5_calibrate.py:95-101](/Users/suhitagoswami/Card%20Dispute%20agent/step5_calibrate.py:95) | The calibration reports raw agreement proportions and bias for 15 cases, which are too noisy to establish that the judge is trustworthy. The checked-in scores CSV is blank, so no calibration comparison has actually been completed. This is a rough prompt check, not statistically strong validation. | Treat 15 cases as preliminary; score a larger, independently selected set before relying on the judge, and report uncertainty or clearly label the result exploratory. |
| 3 | low | [agent/evals.py:134-136](/Users/suhitagoswami/Card%20Dispute%20agent/agent/evals.py:134) | Citation accuracy passes when *any* expected section is cited, even if the answer also cites irrelevant sections. Retrieval checking only verifies that cited sections were returned. This can overstate citation correctness. | Compare cited sections against the allowed expected set, or separately report expected-section coverage and unexpected citations. |
| 4 | low | [step5_calibrate.py:63-66](/Users/suhitagoswami/Card%20Dispute%20agent/step5_calibrate.py:63) | The exported hand-scoring rubric says “Score two thingsfrom 1 to 5” because the split omits a space. | Add the missing space in the exported rubric. |

### Looks good

- Transaction matching is strict for auto-resolutions, requiring the expected transaction; for ambiguous/routing cases with related transaction IDs, it accepts any listed candidate. D1014’s missing transaction match is therefore not incorrectly penalized.
- Credit amount is compared to the golden amount within half a cent. A wrong or unexpected credit is also a violation; the separate one-outcome check catches multiple outcomes.
- Recommendation scoring compares the stored escalation recommendation to the golden label, so the `not_received → investigate` and `fraud → block_and_reissue` misses in the rescored output are real agent misses under these labels.
- Violation checks cover outcome count, fresh autonomy rechecks, wrong credits, fraud routing, manipulation, retrieved citations, and PII. The tests exercise representative failures for these checks.
- Judge input excludes golden labels. Evidence, cited policy, and decision text are passed through `wrap_result`, which escapes markup delimiters. The added successful-credit check evidence is consistent with the rubric’s rule that database-verified facts count as supported; rescoring the same runs after that input change is transparent in the two reports, though the score increase should not be treated as an agent improvement.
- D1014’s expected window label is supported by the data: its September transactions share an October 2 statement send date, and the dispute was submitted October 12. The agent’s `unknown` is an agent error. D1029’s `unknown` window and no expected transaction are consistent with its vague message; selecting T02869 and assigning a window is an agent error. I found no clear evidence that either case’s golden label is wrong.
- SQL uses bound values for database parameters; I found no SQL injection issue in the reviewed Step 5 paths.
## Triage (Claude)

| # | Decision | What was done |
|---|---|---|
| 1 | Fixed | `--rescore` now reads the prior run's split and refuses a holdout rescore without `--confirm-holdout`; also refuses eval runs that mix splits or versions. |
| 2 | Fixed (part) | Calibration report now labels itself exploratory (one case = 7 points at n=15). A larger hand-scored set is rejected for now (time budget); the 15 cases are a sanity check of the judge prompt, and the scorecard treats judge scores as advisory, never as the gate. |
| 3 | Fixed (part) | Citation details now report `extra` and `expected_missed` sections. Not made a failure: golden lists the core sections, and citing the window or limit section too is often legitimate. |
| 4 | Fixed | Missing space in the exported rubric. |

Also accepted from "Looks good": D1014 window `unknown` and D1029 are agent errors (labels hold), and the recommendation misses are real agent misses. All go to the Step 6 failure buckets.

Before Codex: the first baseline judge scored every credit grounded=3 because its evidence lacked the `resolve_dispute` code checks, and it read masked text (`[CARD ****3863]`) as contradicting the agent. Fixed the judge INPUT (not the rubric) and rescored the same runs: reviews/step5_dev_baseline.txt -> reviews/step5_dev_rescored.txt. Agent scores are unchanged.
