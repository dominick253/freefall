"""compare.py results.jsonl [label ...]: runs of realworld.py side by side (passed/runs and median seconds and steps per task)."""
import json, sys
from statistics import median
rows = [json.loads(line) for line in open(sys.argv[1])]
labels = sys.argv[2:] or list(dict.fromkeys(r["label"] for r in rows))
print(f"{'task':10}" + "".join(f"{label:>24}" for label in labels))
for task in [*dict.fromkeys(r["task"] for r in rows), None]:
    cells = []
    for label in labels:
        got = [r for r in rows if r["label"] == label and task in (None, r["task"])]
        mid = sum if task is None else median
        cells.append(f"{sum(r['ok'] for r in got)}/{len(got)} {mid(r['seconds'] for r in got):6.0f}s {mid(r['steps'] for r in got):4.0f}" if got else "-")
    print(f"{task or 'TOTAL':10}" + "".join(f"{c:>24}" for c in cells))
