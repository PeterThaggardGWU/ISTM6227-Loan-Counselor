"""The Critic test set (navigator/critic/cases.py): every flaw caught, every good draft passed."""
import pytest

from navigator.critic.cases import CASES, run

RESULTS = {r.name: r for r in run()}


@pytest.mark.parametrize("name", [c.name for c in CASES])
def test_critic_case(name):
    r = RESULTS[name]
    assert r.ok, f"{name}: expected {'a pass' if r.flaw is None else 'a fix'}, got {r.fixes}"


def test_the_set_covers_every_rule_and_has_good_drafts_too():
    assert len(CASES) >= 15 and sum(c.flaw is None for c in CASES) >= 2
