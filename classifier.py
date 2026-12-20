"""Rule-based request classifier: guesses the tier a request needs from cheap signals.

It runs before any model call, so it must be fast and free. It will sometimes guess
too low; the quality check + escalation in the router catches most of those.
"""
import re

HARD = re.compile(r"\b(prove|step by step|reason|analy[sz]e|trade-?offs?|compare|plan|architect|debug|why does)\b", re.I)
MEDIUM = re.compile(r"\b(json|extract|code|sql|function|regex|summari[sz]e|rewrite|table)\b", re.I)


def classify(prompt: str, needs_json: bool = False) -> int:
    if len(prompt) > 2000 or HARD.search(prompt):
        return 3
    if needs_json or MEDIUM.search(prompt) or len(prompt) > 600:
        return 2
    return 1
