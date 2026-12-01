from step6_compare import summarize


def test_one_root_cause_per_dispute():
    rows = [("D1", "accuracy", "txn_match", 0.0, False), ("D1", "accuracy", "type", 0.0, False),
            ("D1", "accuracy", "recommendation", 0.0, False),
            ("D2", "accuracy", "recommendation", 0.0, False), ("D2", "accuracy", "txn_match", 1.0, True),
            ("D3", "accuracy", "credit_amount", None, None), ("D3", "accuracy", "txn_match", 1.0, True),
            ("D3", "violation", "one_outcome", 0.0, False), ("D3", "ops", "cost_usd", 0.03, None)]
    s = summarize(rows)
    assert s["causes"] == {"wrong transaction": 1, "wrong recommendation": 1}
    assert s["cell"]["txn_match"] == "2/3" and s["cell"]["credit_amount"] == "n/a"
    assert s["violations"] == 1 and s["failed"] == ["D1", "D2"] and abs(s["cost"] - 0.03) < 1e-9


def test_unknown_metric_and_missing_ops_do_not_crash():
    s = summarize([("D9", "accuracy", "some_new_metric", 0.0, False)])
    assert s["causes"] == {"other accuracy failure": 1}
    assert s["cost"] is None and s["latency"] is None and s["steps"] is None
