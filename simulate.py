"""Seeded traffic simulator. EVERYTHING HERE IS SIMULATED: prompts, model accuracy,
latency, outages and prices are synthetic and chosen to be plausible, not measured.

Each request has a hidden difficulty (1-3). A model answers correctly with high
probability at or above that tier and less often below it. A quality check (think:
JSON validation, refusal and length checks) catches most, not all, wrong answers.
"""
import random

from catalog import LARGEST
from router import Request

TEMPLATES = {
    1: ["What are your opening hours on {x}?", "Translate '{x}' to Spanish.", "Classify this review as positive or negative: {x}",
        "Is order {n} shipped?", "Give a one-line greeting for {x}."],
    2: ["Extract the name, date and amount from this invoice as JSON: {x}", "Summarize this support ticket in 3 bullets: {x}",
        "Write SQL to count orders per region for {x}.", "Rewrite this email to be more formal: {x}"],
    3: ["Compare the trade-offs of these two pricing plans for {x} and recommend one.", "Debug why this function returns None for {x}.",
        "Plan a migration from a monolith to services for {x}, step by step.", "Analyze the churn drivers in this cohort data: {x}"],
}
# Hard requests sometimes look easy (no keyword cue): the classifier will under-route them.
DISGUISED_HARD = ["Quick question about {x}: which plan should we pick?", "Can you check this for {x}?"]
WORDS = ["Acme", "Lisbon", "the Q3 cohort", "order 1009", "a coffee shop", "Team Blue", "the beta app", "Friday"]
SUCCESS = {0: 0.97, 1: 0.55, 2: 0.25}          # by how many tiers the model is below the need


def make_traffic(seed=7, days=7, per_day=600, tenants=("tenant-a", "tenant-b", "tenant-c"), repeat_rate=0.18):
    rng = random.Random(seed)
    reqs, seen = [], []
    for day in range(days):
        for _ in range(per_day):
            if seen and rng.random() < repeat_rate:
                r = rng.choice(seen)
                reqs.append(Request(rng.choice(tenants), r.prompt, r.tokens_in, r.tokens_out, day, r.needs_json, r.difficulty))
                continue
            d = rng.choices([1, 2, 3], weights=[55, 30, 15])[0]
            pool = TEMPLATES[d] + (DISGUISED_HARD if d == 3 else [])
            prompt = rng.choice(pool).format(x=rng.choice(WORDS), n=rng.randint(1000, 9999)) + f" #{rng.randint(0, 10**6)}"
            tin = int(rng.uniform(150, 600) * d)
            tout = int(rng.uniform(80, 300) * d)
            r = Request(rng.choice(tenants), prompt, tin, tout, day, "JSON" in prompt, d)
            reqs.append(r)
            seen.append(r)
    return reqs


class SimClient:
    def __init__(self, seed=7, outage_day=4, outage_model="medium-a", outage_rate=0.5, check_miss=0.2, false_alarm=0.02):
        self.rng = random.Random(seed * 31 + 1)
        self.outage_day, self.outage_model, self.outage_rate = outage_day, outage_model, outage_rate
        self.check_miss, self.false_alarm = check_miss, false_alarm

    def __call__(self, model, req):
        rng = self.rng
        latency = model.latency_ms * rng.lognormvariate(0, 0.35) * (1 + req.tokens_out / 2000)
        if req.day == self.outage_day and model.name == self.outage_model and rng.random() < self.outage_rate:
            return "", False, False, latency, "503 provider error"
        gap = max(0, req.difficulty - model.tier)
        correct = rng.random() < SUCCESS[min(gap, 2)]
        passed = (rng.random() > self.false_alarm) if correct else (rng.random() < self.check_miss)
        return f"[{model.name}] answer", passed, correct, latency, None


def always_largest(reqs, seed=7):
    """Baseline: every request to the largest model, no cache, no routing."""
    client = SimClient(seed)
    rows = []
    for r in reqs:
        _, passed, correct, latency, err = client(LARGEST, r)
        rows.append({"day": r.day, "cost": LARGEST.cost(r.tokens_in, r.tokens_out), "latency": latency,
                     "usable": correct and not err})
    return rows
