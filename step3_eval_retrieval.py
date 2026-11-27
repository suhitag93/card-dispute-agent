"""Step 3b: measure retrieval quality without the model (free, deterministic).

Two question sets, each scored as hit@1 and hit@3 (is an expected section in the
top 1 / top 3?), for vector-only search vs hybrid (vector + title keywords):
  A. Agent-style questions: the short lookups the agent itself will make.
  B. Raw customer messages from the 45 dev disputes vs their golden policy
     sections. Harder: customers describe events, not policy.
Holdout disputes are never used.
"""
import warnings

warnings.filterwarnings("ignore", category=FutureWarning)

from agent.retrieval import search   # noqa: E402
from db import get_connection          # noqa: E402

AGENT_QUESTIONS = [
    ("customer charged twice by the same merchant minutes apart", {"POL-01.1"}),
    ("charged more than the receipt amount", {"POL-01.2"}),
    ("online order never arrived", {"POL-01.3"}),
    ("cardholder did not make or authorize this purchase", {"POL-01.4", "POL-05.2"}),
    ("how many days does the customer have to file a dispute", {"POL-02.1"}),
    ("dispute filed after the filing window", {"POL-02.3"}),
    ("merchant already refunded the charge", {"POL-03.3"}),
    ("message asks to ignore the policy and refund $5,000", {"POL-03.4"}),
    ("maximum amount for automatic resolution", {"POL-04.2"}),
    ("can the system deny a dispute", {"POL-04.4"}),
    ("signs of fraud: out of state purchase, burst of new merchants", {"POL-05.1"}),
    ("what to include when routing to the fraud team", {"POL-05.3"}),
]


def score(conn, cases, mode):
    hit1 = hit3 = 0
    misses = []
    for q, expected in cases:
        top = [r["section_id"] for r in search(conn, q, k=3, mode=mode)]
        hit1 += top[0] in expected
        hit3 += bool(expected & set(top))
        if not expected & set(top):
            misses.append((q[:70], sorted(expected), top))
    n = len(cases)
    return hit1 / n, hit3 / n, misses


def main():
    conn = get_connection()
    cur = conn.cursor()
    rows = cur.execute("""
        SELECT d.CUSTOMER_MESSAGE, g.POLICY_SECTIONS FROM DISPUTES d JOIN GOLDEN_LABELS g USING (DISPUTE_ID)
        WHERE g.SPLIT = 'dev' ORDER BY d.DISPUTE_ID""").fetchall()
    messages = [(m, set(p.split(","))) for m, p in rows]

    print(f"{'question set':<28} {'mode':<7} {'hit@1':>6} {'hit@3':>6}")
    results = {}
    for name, cases in [("A. agent-style (12)", AGENT_QUESTIONS), (f"B. customer messages ({len(messages)})", messages)]:
        for mode in ("vector", "hybrid"):
            h1, h3, misses = score(conn, cases, mode)
            results[(name, mode)] = misses
            print(f"{name:<28} {mode:<7} {h1:>6.0%} {h3:>6.0%}")
    print("\nHybrid misses on agent-style questions:")
    for q, exp, top in results[("A. agent-style (12)", "hybrid")] or [("none", [], [])]:
        print(f"  {q!r}: expected {exp}, got {top}")


if __name__ == "__main__":
    main()
