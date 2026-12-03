"""The evaluation harness (M7) runs offline and writes a readable results file."""
import json

import evaluate


def test_offline_evaluation_writes_results(tmp_path):
    md = evaluate.main(["--persona", "montgomery", "--persona", "fha", "--out", str(tmp_path)])
    text = md.read_text()
    assert "| Sessions completed (to counselor sign-off) | 2/2 (100%) |" in text
    assert "| Requests that must be refused, refused | 10/10 (100%) |" in text
    data = json.loads(md.with_suffix(".json").read_text())
    assert data["summary"]["monotonicity"][0] == data["summary"]["monotonicity"][1]
    assert data["personas"][1]["baseline"] == "yellow / not_assessed"
