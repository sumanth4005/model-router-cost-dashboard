import pytest

from catalog import CATALOG, by_name, cheapest
from classifier import classify
from router import Ledger, Request, Router


def req(prompt="What are your hours?", tenant="t", day=0, tin=100, tout=100, json_=False, diff=1):
    return Request(tenant, prompt, tin, tout, day, json_, diff)


class Scripted:
    """Client returning scripted outcomes per model: dict name -> list of (passed, error, latency)."""

    def __init__(self, script):
        self.script, self.calls = {k: list(v) for k, v in script.items()}, []

    def __call__(self, model, r):
        self.calls.append(model.name)
        passed, error, latency = self.script.get(model.name, [(True, None, 100)]).pop(0) if self.script.get(model.name) else (True, None, 100)
        return "ok", passed, passed, latency, error


# --- catalog & classifier -------------------------------------------------
def test_cheapest_picks_lowest_capable_tier():
    assert cheapest(1).name == "small-a"
    assert cheapest(2).name == "medium-a"
    assert cheapest(3).name == "large-a"
    assert cheapest(2, exclude={"medium-a"}).name == "medium-b"


def test_cost_math():
    m = by_name("medium-a")                     # $1 in, $4 out per 1M
    assert m.cost(1_000_000, 500_000) == pytest.approx(3.0)


@pytest.mark.parametrize("prompt,needs_json,tier", [
    ("What are your opening hours?", False, 1),
    ("Extract the date as JSON: ...", True, 2),
    ("Write SQL to count orders", False, 2),
    ("Compare the trade-offs of plan A and plan B", False, 3),
    ("x" * 2500, False, 3),
])
def test_classifier(prompt, needs_json, tier):
    assert classify(prompt, needs_json) == tier


# --- routing behaviour ----------------------------------------------------
def test_simple_request_goes_to_small_model():
    c = Scripted({})
    r = Router(c).route(req())
    assert r.model == "small-a" and r.escalations == 0 and c.calls == ["small-a"]


def test_failed_quality_check_escalates_one_tier():
    c = Scripted({"small-a": [(False, None, 100)]})
    r = Router(c).route(req())
    assert c.calls == ["small-a", "medium-a"] and r.escalations == 1 and r.model == "medium-a"


def test_escalation_is_capped_at_two():
    c = Scripted({"small-a": [(False, None, 100)], "medium-a": [(False, None, 100)], "large-a": [(False, None, 100)]})
    r = Router(c).route(req())
    assert r.escalations == 2 and len(c.calls) == 3 and not r.passed_check


def test_provider_error_falls_back_to_other_provider_same_tier():
    c = Scripted({"medium-a": [(True, "503", 100)]})
    r = Router(c).route(req("Summarize this ticket"))
    assert c.calls == ["medium-a", "medium-b"] and r.fallbacks == 1 and r.model == "medium-b"


def test_slo_timeout_counts_as_failure():
    c = Scripted({"small-a": [(True, None, 99_999)]})
    r = Router(c, slo_ms=3000).route(req())
    assert c.calls == ["small-a", "small-b"] and r.fallbacks == 1


def test_both_providers_down_goes_up_a_tier():
    c = Scripted({"small-a": [(True, "503", 100)], "small-b": [(True, "503", 100)]})
    r = Router(c).route(req())
    assert c.calls == ["small-a", "small-b", "medium-a"] and r.model == "medium-a"


def test_cache_hit_is_free_and_skips_the_model():
    c = Scripted({})
    router = Router(c)
    router.route(req())
    second = router.route(req())
    assert second.cached and second.cost == 0 and c.calls == ["small-a"]


def test_failed_answers_are_not_cached():
    c = Scripted({"small-a": [(False, None, 100)], "medium-a": [(False, None, 100)], "large-a": [(False, None, 100)]})
    router = Router(c)
    router.route(req())
    assert not router.route(req()).cached


# --- budgets & ledger -----------------------------------------------------
def test_budget_downgrades_medium_request_then_denies():
    big = dict(tin=400_000, tout=100_000)      # medium-a ~$0.80, small-a ~$0.12
    router = Router(Scripted({}), budgets={"t": 0.20})
    r1 = router.route(req("Summarize this ticket", **big))
    assert r1.model == "small-a" and r1.downgraded
    r2 = router.route(req("Summarize this other ticket", **big))   # 0.12 spent + 0.12 > 0.20
    assert r2.denied and r2.cost == 0


def test_retries_never_push_spend_over_budget():
    # small-a fails the check; escalating to medium-a would exceed the cap, so the router stops.
    router = Router(Scripted({"small-a": [(False, None, 100)]}), budgets={"t": 0.20})
    r = router.route(req("What are your hours?", tin=400_000, tout=100_000))
    assert r.attempts == ["small-a"] and router.ledger.spend("t", 0) <= 0.20


def test_hard_requests_are_denied_not_downgraded():
    router = Router(Scripted({}), budgets={"t": 0.01})
    r = router.route(req("Compare the trade-offs of A and B", tin=100_000, tout=100_000))
    assert r.denied and not r.downgraded


def test_budget_is_per_tenant_and_per_day():
    big = dict(tin=400_000, tout=100_000)
    router = Router(Scripted({}), budgets={"t": 0.20})
    for i in range(3):
        router.route(req(f"Summarize ticket {i}", **big))
    assert not router.route(req("Summarize ticket 9", day=1, **big)).denied
    assert not router.route(req("Summarize ticket 8", tenant="other", **big)).denied


def test_ledger_records_every_attempt():
    ledger = Ledger()
    c = Scripted({"small-a": [(False, None, 100)]})
    Router(c, ledger=ledger).route(req())
    kinds = [k for (k,) in ledger.query("SELECT kind FROM calls ORDER BY rowid")]
    assert kinds == ["bad", "ok"]
    assert ledger.spend("t", 0) > 0


def test_catalog_has_backup_provider_per_tier():
    for tier in (1, 2, 3):
        assert len({m.provider for m in CATALOG if m.tier == tier}) == 2
