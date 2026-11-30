"""B1: the API takes income in dollars; the models were trained on HMDA income in thousands."""
import ast
from pathlib import Path

from schemas import HMDA_INCOME_UNIT, income_for_model

HERE = Path(__file__).resolve().parent.parent


def test_dollars_become_hmda_thousands():
    assert HMDA_INCOME_UNIT == 1000
    assert income_for_model(120_000) == 120.0      # inside the training range (p99 = 690)


def test_main_converts_income_before_scoring():
    """profile_to_dict() must not pass dollars straight to the model (checked without loading torch)."""
    tree = ast.parse((HERE / "main.py").read_text())
    fn = next(n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == "profile_to_dict")
    src = ast.get_source_segment((HERE / "main.py").read_text(), fn)
    assert '"income":               income_for_model(profile.income)' in src
