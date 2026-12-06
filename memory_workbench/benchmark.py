import csv
import hashlib
import html
import json
from pathlib import Path
import numpy as np
from .fixtures import gold_cases
from .models import Query


def evaluate(store, harness, output):
    rows = []
    cases = gold_cases()
    for case in cases:
        request = {k: v for k, v in case.items() if k not in ("id", "value")}
        current = harness.run("alpha", Query(**request, run_id="bench-" + case["id"]))
        baseline = store.baseline("alpha", case["entity"], case["key"])
        expected = case["value"]
        expected_status = "answer" if expected is not None else "review"
        rows.append(
            {
                "id": case["id"],
                "expected": expected,
                "baseline": baseline["value"],
                "memory": current["value"],
                "baseline_correct": baseline["value"] == expected
                and baseline["status"] == expected_status,
                "memory_correct": current["value"] == expected
                and current["status"] == expected_status,
                "expected_review": expected is None,
                "predicted_review": current["status"] == "review",
                "evidence_count": len(current["evidence_ids"]),
                "elapsed_ms": current["elapsed_ms"],
                "model_calls": current["model_calls"],
                "tool_calls": current["tool_calls"],
            }
        )
    before = np.array([r["baseline_correct"] for r in rows], dtype=float)
    after = np.array([r["memory_correct"] for r in rows], dtype=float)
    rng = np.random.default_rng(44)
    indices = rng.integers(0, len(rows), (2000, len(rows)))
    delta = (after - before)[indices].mean(axis=1)
    tp = sum(r["expected_review"] and r["predicted_review"] for r in rows)
    fp = sum(not r["expected_review"] and r["predicted_review"] for r in rows)
    fn = sum(r["expected_review"] and not r["predicted_review"] for r in rows)
    summary = {
        "cases": len(rows),
        "data": "hand-authored synthetic fixtures",
        "provider": "deterministic reference; no measured LLM accuracy",
        "latest_record_accuracy": float(before.mean()),
        "temporal_memory_accuracy": float(after.mean()),
        "paired_accuracy_delta": float((after - before).mean()),
        "bootstrap_95_interval": np.quantile(delta, [0.025, 0.975]).tolist(),
        "abstention_precision": tp / (tp + fp) if tp + fp else 0,
        "abstention_recall": tp / (tp + fn) if tp + fn else 0,
        "dataset_sha256": hashlib.sha256(
            json.dumps(cases, sort_keys=True).encode()
        ).hexdigest(),
        "limits": "Tiny constructed dataset; the baseline intentionally ignores time/conflicts. Interval describes resampling these cases only; no production or model-quality claim.",
    }
    out = Path(output)
    out.mkdir(parents=True, exist_ok=True)
    (out / "report.json").write_text(
        json.dumps({"summary": summary, "cases": rows}, indent=2)
    )
    with (out / "cases.csv").open("w") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    cells = "".join(
        "<tr>"
        + "".join(
            "<td>" + html.escape(str(r[k])) + "</td>"
            for k in ("id", "expected", "baseline", "memory", "memory_correct")
        )
        + "</tr>"
        for r in rows
    )
    (out / "report.html").write_text(
        '<!doctype html><meta charset="utf-8"><title>Memory benchmark</title><style>body{font:15px system-ui;margin:40px;max-width:1100px}td,th{padding:10px;border:1px solid #ddd}table{border-collapse:collapse}pre{white-space:pre-wrap;background:#eef2f4;padding:20px}</style><h1>Research Memory Benchmark</h1><pre>'
        + html.escape(json.dumps(summary, indent=2))
        + "</pre><table><tr><th>Case</th><th>Gold</th><th>Latest record</th><th>Memory harness</th><th>Correct</th></tr>"
        + cells
        + "</table>"
    )
    return summary
