"""Score only after retrieval. The ranking module never opens answer keys."""
from pathlib import Path
from statistics import mean, median
from time import perf_counter_ns
import hashlib
import json

from retrieval import TOP_K, Query, prompt_evidence, retrieve

ROOT = Path(__file__).with_name("fixtures")


def load(f):
    return json.loads((ROOT/f).read_text())


def verify_manifest():
    for line in (ROOT/"freeze.sha256").read_text().splitlines():
        digest, name = line.split()
        if hashlib.sha256((ROOT/name).read_bytes()).hexdigest() != digest:
            raise ValueError(f"Frozen file changed: {name}")


def metric(ids,key):
    relevant = set(key["critical"] + key["useful"] + key["optional"])
    actual = set(ids)
    return {"precision":len(actual & relevant)/len(actual) if actual else 0,
            "precision_at_5":len(actual & relevant)/TOP_K,
            "recall":len(actual & relevant)/len(relevant) if relevant else 0,
            "critical_recall":len(actual & set(key["critical"]))/len(key["critical"]),
            "violations":len(actual & set(key["prohibited"]))}


def run(repeats=15, tokenizer=None):
    verify_manifest()
    output = {}
    for size, keys in load("heldout-keys.json").items():
        rows = load(f"memory-{size}.json")
        output[size] = {}
        for method in "ABC":
            summary = []
            for key in keys:
                q = Query(key["id"],key["subject"],key["domain"],tuple(key["features"]),key["scope"],key["day"])
                times = []
                for _ in range(repeats):
                    start = perf_counter_ns()
                    result = retrieve(rows,q,method)
                    times.append((perf_counter_ns()-start)/1000)
                by_id = {r["id"]:r for r in rows}
                text = prompt_evidence([by_id[i] for i in result["ids"]])
                count = len(tokenizer.encode(text).ids) if tokenizer else None
                summary.append(dict(query=q.id,ids=result["ids"],evidence_bytes=result["evidence_bytes"],
                                    evidence_tokens=count,
                                    latency_us=median(times),
                                    selected_critical_ids=[i for i in result["ids"] if i in key["critical"]],
                                    excluded_prohibited={i:result["exclusions"][i] for i in key["prohibited"]
                                                         if i in result["exclusions"]},
                                    **metric(result["ids"],key)))
            output[size][method] = dict(
                precision=mean(r["precision"] for r in summary), query_count=len(summary),
                precision_at_5=mean(r["precision_at_5"] for r in summary),recall=mean(r["recall"] for r in summary),
                critical_recall=mean(r["critical_recall"] for r in summary),
                violations=sum(r["violations"] for r in summary),
                latency_us=round(median(r["latency_us"] for r in summary),2),
                max_evidence_bytes=max(r["evidence_bytes"] for r in summary),
                max_evidence_tokens=max(r["evidence_tokens"] for r in summary) if tokenizer else None,queries=summary)
    return output


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--tokenizer", type=Path)
    args = parser.parse_args()
    tokenizer = None
    if args.tokenizer:
        from tokenizers import Tokenizer
        tokenizer = Tokenizer.from_file(str(args.tokenizer))
    print(json.dumps(run(tokenizer=tokenizer),ensure_ascii=False,indent=2))
