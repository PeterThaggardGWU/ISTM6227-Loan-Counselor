"""Fake Claude drafts that follow the Explainer's three-part format (rule 9), for tests.

    writer("Your odds look solid.")              -> a fake `structured` for the Explainer
    writer("first draft", "second draft")        -> one draft per call, in order
    compliant("text", facts)                     -> the NarrativeDraft itself

`text` goes in "Where you stand"; "Why" names the first risk factor and "What would help" the
change ranked first, read from the facts the Explainer sends, so the Critic's coverage check
passes and each test checks only what it is about.
"""
import json

from navigator.explainer.writer import NarrativeDraft


def compliant(text: str, facts: dict, **parts) -> NarrativeDraft:
    factor = next((v.split(":", 1)[0] for k, v in sorted(facts.items()) if k.startswith("risk_factor_")),
                  "Your monthly debts")
    top = facts.get("suggestion_1", "").split(":", 1)[0] or facts.get("what_if_idea_1", "a larger down payment")
    return NarrativeDraft(**{"where_you_stand": text, "why": f"{factor} matters most here.",
                             "what_would_help": f"One option: {top}.", **parts})


def writer(*texts: str):
    queue = list(texts)

    def call(output, **kwargs):
        facts = json.loads(kwargs["user"])["facts"]
        return compliant(queue.pop(0) if len(queue) > 1 else queue[0], facts)
    return call
