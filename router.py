"""The router: cheapest capable model, then guardrails.

For each request:
 1. Cache: an exact repeat of a prompt costs nothing.
 2. Classify -> required tier -> cheapest model at that tier.
 3. Budget: if the tenant's daily budget can't cover the estimate, downgrade one tier
    (only for requests that don't need tier 3), otherwise deny.
 4. Call. On an error or SLO timeout, fall back to the same tier on the other provider.
 5. Quality check failed -> escalate one tier (at most twice).
Every attempt (retries included) is checked against the budget and written to the
SQLite cost ledger.
"""
import hashlib
import sqlite3
from dataclasses import dataclass, field

from catalog import CATALOG, Model, cheapest
from classifier import classify


@dataclass
class Request:
    tenant: str
    prompt: str
    tokens_in: int
    tokens_out: int
    day: int = 0
    needs_json: bool = False
    difficulty: int | None = None      # hidden truth, only used by the simulator


@dataclass
class Response:
    model: str | None
    text: str = ""
    cost: float = 0.0
    latency_ms: float = 0.0
    cached: bool = False
    escalations: int = 0
    fallbacks: int = 0
    passed_check: bool = False
    correct: bool | None = None        # truth, only known in simulation
    denied: bool = False
    downgraded: bool = False
    attempts: list = field(default_factory=list)


class Ledger:
    def __init__(self, path=":memory:"):
        self.db = sqlite3.connect(path)
        self.db.execute("""CREATE TABLE IF NOT EXISTS calls (
            day INT, tenant TEXT, model TEXT, cost REAL, latency_ms REAL,
            cached INT, ok INT, kind TEXT)""")

    def add(self, day, tenant, model, cost, latency, cached, ok, kind):
        self.db.execute("INSERT INTO calls VALUES (?,?,?,?,?,?,?,?)", (day, tenant, model, cost, latency, int(cached), int(ok), kind))

    def spend(self, tenant, day) -> float:
        return self.db.execute("SELECT COALESCE(SUM(cost),0) FROM calls WHERE tenant=? AND day=?", (tenant, day)).fetchone()[0]

    def query(self, sql, *args):
        return self.db.execute(sql, args).fetchall()


class Router:
    def __init__(self, client, budgets: dict | None = None, slo_ms: int = 3000, use_cache=True, ledger=None):
        """client(model, request) -> (text, passed_check, correct, latency_ms, error)"""
        self.client, self.budgets, self.slo_ms = client, budgets or {}, slo_ms
        self.use_cache, self.cache = use_cache, {}
        self.ledger = ledger or Ledger()

    @staticmethod
    def _key(req):
        return hashlib.sha256(f"{req.prompt}\x00{req.needs_json}".encode()).hexdigest()

    def _budget_ok(self, req, model):
        cap = self.budgets.get(req.tenant)
        return cap is None or self.ledger.spend(req.tenant, req.day) + model.cost(req.tokens_in, req.tokens_out) <= cap

    def route(self, req: Request) -> Response:
        key = self._key(req)
        if self.use_cache and key in self.cache:
            hit = self.cache[key]
            self.ledger.add(req.day, req.tenant, hit.model, 0.0, 5.0, True, True, "cache")
            return Response(hit.model, hit.text, 0.0, 5.0, cached=True, passed_check=True, correct=hit.correct)

        tier = classify(req.prompt, req.needs_json)
        downgraded = False
        model = cheapest(tier)
        if not self._budget_ok(req, model):
            lower = cheapest(tier - 1) if tier == 2 else None
            if lower and self._budget_ok(req, lower):
                model, downgraded = lower, True
            else:
                self.ledger.add(req.day, req.tenant, None, 0.0, 0.0, False, False, "denied")
                return Response(None, denied=True)

        resp, tried = Response(model.name, downgraded=downgraded), set()
        while model is not None:
            if resp.attempts and not self._budget_ok(req, model):
                break                                          # retries must also fit the budget
            tried.add(model.name)
            text, passed, correct, latency, error = self.client(model, req)
            cost = model.cost(req.tokens_in, req.tokens_out)
            resp.cost += cost
            resp.latency_ms += min(latency, self.slo_ms) if error or latency > self.slo_ms else latency
            resp.attempts.append(model.name)
            failed_call = error or latency > self.slo_ms
            self.ledger.add(req.day, req.tenant, model.name, cost, latency, False, not failed_call and passed,
                            "error" if failed_call else ("ok" if passed else "bad"))
            if failed_call:                                   # SLO fallback: same tier, other provider
                resp.fallbacks += 1
                model = next((m for m in CATALOG if m.tier == model.tier and m.name not in tried), None) \
                    or cheapest(model.tier + 1, exclude=tried)
                continue
            resp.model, resp.text, resp.passed_check, resp.correct = model.name, text, passed, correct
            if passed or resp.escalations >= 2 or model.tier == 3:
                break
            resp.escalations += 1                              # quality check failed: go up a tier
            model = cheapest(model.tier + 1, exclude=tried)
        if self.use_cache and resp.passed_check:
            self.cache[key] = resp
        return resp
