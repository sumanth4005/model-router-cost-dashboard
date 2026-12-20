from evaluate import budget_demo, run
from simulate import make_traffic


def test_traffic_is_reproducible():
    a, b = make_traffic(3), make_traffic(3)
    assert [r.prompt for r in a] == [r.prompt for r in b] and len(a) == 4200


def test_router_beats_baseline_on_cost_without_losing_quality(tmp_path, monkeypatch):
    m = run(7, verbose=False, dashboard=False)
    assert m["saved"] > 0.5
    assert m["router_usable"] >= m["base_usable"] - 0.01
    assert m["outage_fallbacks"] > 0 and m["outage_usable"] > 0.95


def test_results_hold_across_seeds():
    for s in (1, 2, 3):
        m = run(s, verbose=False, dashboard=False)
        assert m["saved"] > 0.5 and m["router_usable"] >= m["base_usable"] - 0.01


def test_budget_cap_is_never_exceeded():
    b = budget_demo(7, cap=0.30)
    assert b["max_day_spend"] <= 0.30 + 1e-9 and b["denied"] > 0


def test_dashboard_written(tmp_path, monkeypatch):
    import evaluate
    monkeypatch.setattr(evaluate, "HERE", tmp_path)
    run(7, verbose=False, dashboard=True)
    html = (tmp_path / "dashboard.html").read_text()
    assert "cheaper than always-largest" in html and "<svg" in html
