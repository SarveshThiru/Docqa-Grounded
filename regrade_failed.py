import json
import sys
import time

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

from docqa.eval.answers import _pages, gold_text, judge
from docqa.llm import chat

d = "runs/2026-12-07T14-20_nemotron-35-bolt-e4b_hybrid_k8_judge-step-5-preview"
rec = [json.loads(l) for l in open(f"{d}/records.jsonl", encoding="utf-8")]
pages = _pages()
failed = [r for r in rec if "grade" in r and "correctness" not in r["grade"]]

print("Re-grading", len(failed), "failed questions with inkling-2-small")

for i, r in enumerate(failed):
    gold = [tuple(g) for g in r["gold"]]
    cited = [(n, h["content"]) for n, h in enumerate(r["retrieved"], 1) if (h["doc"], h["page"]) in r["citations"]]
    t = time.perf_counter()
    g = judge(r["question"], gold_text(pages, gold), r["answer"], cited, "thinkingmachines/inkling-2-small")
    r["grade"] = g
    r["unsupported_pages"] = [
        list(r["retrieved"][n-1].values()) for n in g.get("unsupported", [])
        if 1 <= n <= len(r["retrieved"])
    ]
    print(f"{i+1:>2}/{len(failed)} {r['qid']:<30} {time.perf_counter()-t:6.1f}s -> {g.get('correctness','?')} {str(g.get('reason',g.get('error','')))[:80]}")

# Write back
with open(f"{d}/records.jsonl", "w", encoding="utf-8") as f:
    for r in rec:
        f.write(json.dumps(r, ensure_ascii=False) + "\n")
print("Written back")
