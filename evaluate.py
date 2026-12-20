"""Runs the simulated week through the router and through an always-largest baseline,
prints the comparison and writes dashboard.html. All numbers are from SIMULATION.

    python evaluate.py            # seed 7
    python evaluate.py --seeds    # robustness across seeds 1-5
"""
import statistics
import sys
from pathlib import Path

from dashboard import write_dashboard
from router import Ledger, Router
from simulate import SimClient, always_largest, make_traffic

HERE = Path(__file__).parent


def budget_demo(seed=7, cap=0.30):
    """tenant-c gets a hard daily cap; shows downgrades and denials instead of overspend."""
    reqs = make_traffic(seed)
    router = Router(SimClient(seed), budgets={"tenant-c": cap})
    resps = [(r, router.route(r)) for r in reqs]
    c = [x for r, x in resps if r.tenant == "tenant-c"]
    worst = max(router.ledger.spend("tenant-c", d) for d in range(7))
    return {"cap": cap, "downgraded": sum(x.downgraded for x in c), "denied": sum(x.denied for x in c),
            "requests": len(c), "max_day_spend": worst}


def p95(xs):
    return statistics.quantiles(xs, n=20)[18]


def run(seed=7, budgets=None, verbose=True, dashboard=True):
    reqs = make_traffic(seed)
    ledger = Ledger()
    router = Router(SimClient(seed), budgets=budgets or {}, ledger=ledger)
    resps = [router.route(r) for r in reqs]
    base = always_largest(reqs, seed)

    served = [x for x in resps if not x.denied]
    m = {
        "requests": len(reqs),
        "router_cost": sum(x.cost for x in resps),
        "base_cost": sum(b["cost"] for b in base),
        "router_usable": sum(bool(x.correct) for x in resps) / len(resps),
        "base_usable": sum(b["usable"] for b in base) / len(base),
        "cache_hit": sum(x.cached for x in resps) / len(resps),
        "router_p95": p95([x.latency_ms for x in served]),
        "base_p95": p95([b["latency"] for b in base]),
        "escalations": sum(x.escalations for x in resps),
        "fallbacks": sum(x.fallbacks for x in resps),
        "denied": sum(x.denied for x in resps),
        "wrong_passed": sum(1 for x in served if x.passed_check and x.correct is False) / len(served),
        "slo_ok": sum(1 for x in served if x.latency_ms <= router.slo_ms and x.model) / len(served),
    }
    m["saved"] = 1 - m["router_cost"] / m["base_cost"]
    outage = [x for x, r in zip(resps, reqs) if r.day == 4 and not x.denied]
    m["outage_fallbacks"] = sum(x.fallbacks for x in outage)
    m["outage_usable"] = sum(bool(x.correct) for x in outage) / len(outage)
    mix = dict(ledger.query("SELECT model, COUNT(*) FROM calls WHERE kind!='cache' AND model IS NOT NULL GROUP BY model"))
    m["mix"] = mix

    if dashboard:
        daily = ledger.query("SELECT day, SUM(cost) FROM calls GROUP BY day ORDER BY day")
        base_daily = [sum(b["cost"] for b in base if b["day"] == d) for d in range(7)]
        write_dashboard(HERE / "dashboard.html", m, [c for _, c in daily], base_daily)
    if verbose:
        print("SIMULATED week (seed %d, %d requests, example prices)" % (seed, m["requests"]))
        print(f"Cost: router ${m['router_cost']:.2f} vs always-largest ${m['base_cost']:.2f} -> {m['saved']:.1%} cheaper")
        print(f"Usable answers: router {m['router_usable']:.2%} vs always-largest {m['base_usable']:.2%}")
        print(f"Cache hit rate {m['cache_hit']:.1%} | escalations {m['escalations']} | fallbacks {m['fallbacks']} | denied (budget) {m['denied']}")
        print(f"p95 latency: router {m['router_p95']:.0f} ms vs always-largest {m['base_p95']:.0f} ms | within SLO {m['slo_ok']:.2%}")
        print(f"Outage day (medium-a failing 50%): {m['outage_fallbacks']} fallbacks, usable {m['outage_usable']:.2%}")
        print(f"Wrong answers that passed the quality check: {m['wrong_passed']:.2%} (the check is not perfect)")
        print("Model mix:", ", ".join(f"{k} {v}" for k, v in sorted(m['mix'].items())))
        b = budget_demo(seed)
        print(f"Budget demo: tenant-c capped at ${b['cap']:.2f}/day -> {b['downgraded']} downgraded, {b['denied']} denied "
              f"of {b['requests']} requests; highest daily spend ${b['max_day_spend']:.2f}")
    return m


if __name__ == "__main__":
    if "--seeds" in sys.argv:
        for s in range(1, 6):
            r = run(s, verbose=False, dashboard=False)
            print(f"seed {s}: {r['saved']:.1%} cheaper, usable {r['router_usable']:.2%} vs {r['base_usable']:.2%}")
    else:
        run()
