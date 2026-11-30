"""Reference scorer for the MRN export bundle (SPEC §15.8). Standalone: Python 3.10+, numpy, lightgbm.

It never imports `mri`. Everything comes from the bundle files: model.txt, feature_spec.json,
calibration.json, tiers.json and reason_codes.json. MRN's Risk service can port it or call it.

    python score_reference.py --bundle <export dir> --check      # reproduce golden_cases.csv, exit 1 on mismatch
    python score_reference.py --bundle <export dir> --json '{"borrower_fico": 700, ...}'

Python API: Scorer(bundle).score(rows) -> list of {raw_score, probability, tier};
Scorer(bundle).reasons(row) -> borrower-facing reasons (reason_codes.json method).
"""
import argparse
import csv
import json
import math
import sys
from pathlib import Path

import lightgbm as lgb
import numpy as np

STRING_INPUTS = {"property_type", "first_time_buyer", "state"}
TOLERANCE = 1e-9   # golden probabilities are written with 10 decimals


def _num(v):
    if v is None or (isinstance(v, str) and v.strip() == ""):
        return math.nan
    return float(v)


def _str(v):
    if v is None or (isinstance(v, float) and math.isnan(v)) or (isinstance(v, str) and v.strip() == ""):
        return None
    return str(v)


class Scorer:
    def __init__(self, bundle):
        b = Path(bundle)
        load = lambda name: json.loads((b / name).read_text())
        self.spec, self.cal, self.tiers, self.reason_codes = (load("feature_spec.json"), load("calibration.json"),
                                                             load("tiers.json"), load("reason_codes.json"))
        self.features = sorted(self.spec["features"], key=lambda f: f["index"])
        self.booster = lgb.Booster(model_file=str(b / "model.txt"))
        if self.booster.feature_name() != [f["name"] for f in self.features]:
            raise ValueError("feature_spec.json order does not match model.txt")

    def matrix(self, rows) -> np.ndarray:
        X = np.full((len(rows), len(self.features)), np.nan, dtype=np.float64)
        for i, r in enumerate(rows):
            for j, f in enumerate(self.features):
                vals = [r.get(k) for k in f["inputs"]]
                op = f["transform"]
                if op == "category":
                    s = _str(vals[0])
                    X[i, j] = f["levels"].index(s) if s in f["levels"] else math.nan
                elif op == "min_present":
                    present = [x for x in map(_num, vals) if not math.isnan(x)]
                    X[i, j] = min(present) if present else math.nan
                elif op == "log":
                    x = _num(vals[0])
                    X[i, j] = math.log(x) if x > 0 else math.nan
                elif op == "identity":
                    X[i, j] = _num(vals[0])
                else:
                    raise ValueError(f"unknown transform {op}")
        return X.astype(self.spec["dtype"])

    def calibrate(self, p: np.ndarray) -> np.ndarray:
        c = self.cal
        if c["method"] == "none":
            return p
        if c["method"] == "platt":
            q = np.clip(p, 1e-9, 1 - 1e-9)
            return 1 / (1 + np.exp(-(c["a"] * np.log(q / (1 - q)) + c["b"])))
        if c["method"] == "isotonic":
            return np.interp(p, c["x"], c["y"])
        raise ValueError(f"unknown calibration {c['method']}")

    def tier(self, p: float) -> str:
        t = self.tiers["cutoffs"]
        return "elevated" if p >= t["elevated_from"] else "moderate" if p >= t["low_below"] else "low"

    def score(self, rows):
        raw = self.booster.predict(self.matrix(rows))
        prob = self.calibrate(raw)
        return [dict(raw_score=float(r), probability=float(p), tier=self.tier(p)) for r, p in zip(raw, prob)]

    def reasons(self, row, n_borrower: int = 3):
        """Groups that raise this borrower's risk most (SHAP, log-odds), per reason_codes.json."""
        contrib = self.booster.predict(self.matrix([row]), pred_contrib=True)[0]
        by_name = {f["name"]: contrib[j] for j, f in enumerate(self.features)}
        out = {"borrower": [], "market": None}
        sums = []
        for g, r in self.reason_codes["groups"].items():
            if r.get("internal"):
                continue
            cond = r.get("show_only_if")
            if cond:
                field, value = (s.strip() for s in cond.split("=="))
                if _num(row.get(field)) != float(value):
                    continue
            sums.append((sum(by_name.get(f, 0.0) for f in r["features"]), g, r))
        for s, g, r in sorted(sums, key=lambda x: x[0], reverse=True):
            if s <= 0:
                break
            item = dict(group=g, text=r["text"], hint=r.get("hint"), contribution=float(s))
            if r["tag"] == "borrower" and len(out["borrower"]) < n_borrower:
                out["borrower"].append(item)
            elif r["tag"] == "market" and out["market"] is None:
                out["market"] = item
        return out


def check(bundle) -> int:
    assert "mri" not in sys.modules, "the reference scorer must not depend on mri"
    sc = Scorer(bundle)
    with open(Path(bundle) / "golden_cases.csv", newline="") as f:
        rows = list(csv.DictReader(f))
    got = sc.score(rows)
    worst, bad = 0.0, []
    for r, g in zip(rows, got):
        d = max(abs(g["raw_score"] - float(r["expected_raw_score"])), abs(g["probability"] - float(r["expected_probability"])))
        worst = max(worst, d)
        if d > TOLERANCE or g["tier"] != r["expected_tier"]:
            bad.append((r["case"], g, r["expected_probability"], r["expected_tier"]))
    # reasons: contributions must add up to the raw score's logit
    c = sc.booster.predict(sc.matrix(rows[:5]), pred_contrib=True).sum(axis=1)
    raw = np.array([g["raw_score"] for g in got[:5]])
    shap_ok = np.allclose(c, np.log(raw / (1 - raw)), atol=1e-6)
    print(f"{len(rows)} golden cases, max abs difference {worst:.2e}, mismatches {len(bad)}, SHAP additivity {shap_ok}")
    for b in bad[:10]:
        print("  MISMATCH", b)
    return 0 if not bad and shap_ok else 1


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--bundle", default=str(Path(__file__).resolve().parent))
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--json", help="one borrower's raw inputs as JSON")
    a = ap.parse_args()
    if a.check:
        sys.exit(check(a.bundle))
    if a.json:
        sc, row = Scorer(a.bundle), json.loads(a.json)
        print(json.dumps({**sc.score([row])[0], "reasons": sc.reasons(row)}, indent=1))


if __name__ == "__main__":
    main()
