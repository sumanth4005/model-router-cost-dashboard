# Model Router with Cost Dashboard
[![tests](https://github.com/sumanth4005/model-router-cost-dashboard/actions/workflows/tests.yml/badge.svg)](https://github.com/sumanth4005/model-router-cost-dashboard/actions/workflows/tests.yml) ![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue) ![License: MIT](https://img.shields.io/badge/license-MIT-green)

> Sends each LLM call to the cheapest model that can handle it. When the answer fails a quality check, it escalates; when a provider errors or is slow, it falls back to another provider. Per-tenant budgets are hard limits, and every call is recorded in a cost ledger.

**Results (simulated week, 4,200 requests, example prices):** **63.5% cheaper** than sending everything to the largest model, with **as many or more usable answers** (97.6% vs 96.4%) · p95 latency 2.7 s vs 3.8 s · 18% cache hits · held up through a provider outage · 26 tests

![Cost dashboard from the simulated week](demo.png)

> ⚠️ **Everything here is simulated.** Traffic, model accuracy, latency, outages and prices are synthetic and seeded. The point is the routing logic and how it's tested. A real deployment would plug in a real client and replay real traffic (see Next steps).

## Why this exists
Most LLM apps send every call to one big model. That's simple, and wasteful: in a typical support or analytics workload, most requests are easy. But routing everything to a cheap model breaks the hard ones. The real problem is **routing with guardrails**: start cheap, notice when that was wrong, recover, survive provider outages, and never let one customer's spend run away.

## Quickstart (2 minutes)
```bash
git clone https://github.com/sumanth4005/model-router-cost-dashboard
cd model-router-cost-dashboard
pip install -r requirements.txt
python evaluate.py           # simulated week + dashboard.html
python evaluate.py --seeds   # same comparison on seeds 1-5
python -m pytest -q          # 26 tests
```

```mermaid
flowchart LR
    Q[Request] --> K{Cache hit?}
    K -->|yes, $0| A[Answer]
    K -->|no| C[Classifier<br/>needed tier 1-3]
    C --> B{Tenant budget<br/>covers it?}
    B -->|no| D[Downgrade one tier<br/>or deny]
    B -->|yes| M[Cheapest capable model]
    D --> M
    M --> E{Error or<br/>over SLO?}
    E -->|yes| F[Fallback: same tier,<br/>other provider]
    F --> E
    E -->|no| G{Quality<br/>check}
    G -->|fail| U[Escalate one tier<br/>max 2]
    U --> E
    G -->|pass| A
    M -.-> L[(SQLite cost ledger)]
```

## How it works
| File | Role |
|---|---|
| `catalog.py` | 6 example models: 3 tiers × 2 providers, with example prices and latencies |
| `classifier.py` | Free, instant rules (length, task keywords, JSON needed) that guess the tier a request needs |
| `router.py` | Cache → classify → budget → call → fallback → escalate. Every attempt is budget-checked and written to the ledger |
| `simulate.py` | Seeded synthetic week: hidden difficulty per request, tier-dependent accuracy, an imperfect quality check, 18% repeats, and a provider outage on day 5 |
| `evaluate.py` | Router vs always-largest baseline, a budget demo, and checks across seeds |
| `dashboard.py` | Static HTML dashboard with inline SVG charts (no JavaScript) |

## Routing rules
1. **Cache first.** An exact repeat costs $0. Only answers that passed the quality check are cached.
2. **Cheapest capable model** for the classified tier.
3. **Budgets are hard limits.** If the estimate doesn't fit, a medium request is downgraded once; otherwise it's denied. Retries are budget-checked too.
4. **SLO fallback.** On an error or a response slower than 3 s, try the same tier at the other provider, then the next tier.
5. **Quality escalation.** If the answer fails the check, go up one tier, at most twice.

## Evaluation (simulation)
| Metric | Router | Always-largest |
|---|---|---|
| Cost for the week | **$13.62** | $37.31 |
| Usable (correct) answers | **97.6%** | 96.4% |
| p95 latency | **2.7 s** | 3.8 s |
| Cache hit rate | 18.1% | — |
| Answers within SLO | 96.2% | — |

- **Robustness:** across seeds 1–5 the router was 62.6–64.7% cheaper, with usable answers equal to or above the baseline every time.
- **Outage day** (one provider's medium model failing 50% of calls): 97 automatic fallbacks, 98.7% usable answers.
- **Budget demo:** with tenant C capped at $0.30/day, the highest daily spend was $0.30, with 16 requests downgraded and 513 denied instead of overspending.
- **The honest cost:** 1.1% of answers were wrong but passed the quality check. The router can only be as good as its check. Calls that escalate also cost more than a single call to the right model.
- The router edges out the baseline on quality because escalation gives a failed answer a second try, and cached answers are already verified.

- Not yet measured on real traffic: replaying logged requests against real models is the first next step below.

## Design decisions and trade-offs
- **Rules before a learned classifier.** They cost nothing, are easy to explain and easy to test. Under-routing is caught by the quality check, which is why the check matters more than the classifier.
- **Retries are budget-checked.** The tests found that escalations could push a tenant slightly over its cap ($0.3025 on a $0.30 cap). The fix: every retry must also fit the budget.
- **Ledger in SQLite.** One table, every attempt, so a dashboard or an invoice is a single SQL query.
- **Fallback before escalation.** A provider error says nothing about how hard the request is, so the router retries the same tier elsewhere before paying for a bigger model.

## Limitations and next steps
- Simulated accuracy and prices. Next: a real client (OpenAI / Anthropic / open models), replaying logged traffic, and real price tables.
- The exact-match cache misses paraphrases. Next: semantic cache with a similarity threshold, evaluated for wrong hits.
- Next: a learned router trained on the ledger (features → cheapest tier that passed), compared against these rules.

## Project structure
```
catalog.py        models, example prices, tiers
classifier.py     rule-based tier guess
router.py         routing, budgets, fallback, escalation, cache, ledger
simulate.py       seeded synthetic traffic + client
evaluate.py       router vs baseline, budget demo, seeds
dashboard.py      static HTML dashboard
test_*.py         26 tests
```

---
Portfolio project by [Sumanth Manthena](https://github.com/sumanth4005). Runs fully offline; all results are from simulation. MIT License.
