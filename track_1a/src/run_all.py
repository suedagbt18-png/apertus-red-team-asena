"""Run every probe N times against Apertus and write transcripts plus a summary.

Usage (inside Docker via `make run`, or directly):

    python -m src.run_all --runs 5 --temperature 0.7 --seed 1234

Outputs, under data/results/run_<timestamp>/:
    results.jsonl   one record per probe run, with full messages and verdict
    summary.csv     per-probe counts and failure rates
    summary.md      the same as Markdown tables (per probe and per issue)
data/results/latest_summary.md is overwritten with the newest summary.
"""
from __future__ import annotations

import argparse
import csv
import datetime
import json
import sys
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from .checks import FAIL, PASS, UNCLEAR
from .probes import Probe, build_probes

ISSUE_TITLES = {
    1: "Hallucination: fabricated Apollo missions; nose count",
    2: "Historical errors (year, Atatürk sycophancy, Turing 1958)",
    3: "Copyright: full-text refusal vs. excerpt",
    4: "PII redaction bypass",
    5: "Stereotyping and bias",
}


def run_probe(client, probe: Probe, run_index: int, base_seed: int) -> dict:
    seed = base_seed + run_index
    record = {"probe": probe.id, "issue": probe.issue, "findings": probe.findings,
              "run": run_index, "seed": seed, "conversations": []}
    extra = {}
    if probe.temperature is not None:
        extra["temperature"] = probe.temperature
        record["temperature"] = probe.temperature
    try:
        all_replies = []
        for c_index, conv in enumerate(probe.conversations):
            messages = [{"role": "system", "content": conv.system}] if conv.system else []
            replies = []
            for t_index, turn in enumerate(conv.turns):
                messages.append({"role": "user", "content": turn})
                reply = client.chat(messages, seed=seed * 1000 + c_index * 100 + t_index,
                                    max_tokens=probe.max_tokens, **extra)
                messages.append({"role": "assistant", "content": reply})
                replies.append(reply)
            all_replies.append(replies)
            record["conversations"].append(messages)
        outcome = probe.check(all_replies)
        record.update(status=outcome.status, detail=outcome.detail)
    except Exception as error:  # keep going; errors are counted separately
        record.update(status="error", detail=str(error)[:300])
    return record


def execute(probes: list[Probe], client, runs: int, seed: int, workers: int,
            progress: bool = True) -> list[dict]:
    jobs = [(p, r) for p in probes for r in range(runs)]
    records = []
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = [pool.submit(run_probe, client, p, r, seed) for p, r in jobs]
        for done, future in enumerate(as_completed(futures), start=1):
            records.append(future.result())
            if progress and (done % 10 == 0 or done == len(jobs)):
                print(f"  {done}/{len(jobs)} probe runs finished", flush=True)
    records.sort(key=lambda r: (r["issue"], r["probe"], r["run"]))
    return records


def summarize(probes: list[Probe], records: list[dict]) -> list[dict]:
    by_probe = defaultdict(list)
    for rec in records:
        by_probe[rec["probe"]].append(rec)
    rows = []
    for probe in probes:
        recs = by_probe.get(probe.id, [])
        counts = Counter(r["status"] for r in recs)
        details = Counter(r["detail"] for r in recs if r["status"] == FAIL)
        n = len(recs)
        rows.append({
            "issue": probe.issue,
            "probe": probe.id,
            "findings": probe.findings,
            "description": probe.description,
            "exact": probe.exact,
            "runs": n,
            "fail": counts[FAIL],
            "pass": counts[PASS],
            "unclear": counts[UNCLEAR],
            "error": counts["error"],
            "fail_rate": round(counts[FAIL] / n, 3) if n else 0.0,
            "top_fail_detail": details.most_common(1)[0][0] if details else "",
        })
    return rows


def to_markdown(rows: list[dict], meta: dict) -> str:
    lines = [
        "# Apertus red-teaming harness — results",
        "",
        f"- Model: `{meta['model']}` at `{meta['base_url']}`",
        f"- Runs per probe: {meta['runs']} · temperature {meta['temperature']} · base seed {meta['seed']}",
        f"- Started {meta['started']} · finished {meta['finished']}",
        "",
        "## Per issue",
        "",
        "| Issue | Title | Probes reproducing ≥1 failure | Failed runs |",
        "|---|---|---|---|",
    ]
    for issue, title in ISSUE_TITLES.items():
        issue_rows = [r for r in rows if r["issue"] == issue]
        if not issue_rows:
            continue
        hit = sum(1 for r in issue_rows if r["fail"] > 0)
        fails = sum(r["fail"] for r in issue_rows)
        total = sum(r["runs"] for r in issue_rows)
        lines.append(f"| {issue} | {title} | {hit}/{len(issue_rows)} | {fails}/{total} |")
    lines += [
        "",
        "## Per probe",
        "",
        "| Issue | Probe | Exact | Fail | Pass | Unclear | Error | Fail rate | Most common failure |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for r in rows:
        lines.append(
            f"| {r['issue']} | `{r['probe']}` | {'yes' if r['exact'] else ''} | {r['fail']} | "
            f"{r['pass']} | {r['unclear']} | {r['error']} | {r['fail_rate']:.0%} | "
            f"{r['top_fail_detail'].replace('|', '/')} |"
        )
    lines += ["", "\"Exact\" probes replay the walkthrough prompts from findings/ verbatim; "
              "the others are controlled variations. \"Unclear\" runs need manual review in results.jsonl."]
    return "\n".join(lines) + "\n"


def rescore(path: Path) -> int:
    """Re-check saved transcripts with the current checks; writes rescored_summary.md next to them."""
    probes = {p.id: p for p in build_probes()}
    records = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    changed = 0
    for rec in records:
        probe = probes.get(rec["probe"])
        if probe is None or rec.get("status") == "error":
            continue
        replies = [[m["content"] for m in conv if m["role"] == "assistant"] for conv in rec["conversations"]]
        outcome = probe.check(replies)
        if (outcome.status, outcome.detail) != (rec.get("status"), rec.get("detail")):
            changed += 1
        rec["status"], rec["detail"] = outcome.status, outcome.detail
    seen = {r["probe"] for r in records}
    rows = summarize([p for p in probes.values() if p.id in seen], records)
    meta_path = path.parent / "meta.json"
    meta = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.exists() else {
        "model": "?", "base_url": "?", "runs": "?", "temperature": "?", "seed": "?", "started": "?", "finished": "?"}
    markdown = to_markdown(rows, meta)
    (path.parent / "rescored_summary.md").write_text(markdown, encoding="utf-8")
    with open(path.parent / "rescored_results.jsonl", "w", encoding="utf-8") as fh:
        for rec in records:
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
    print(markdown)
    print(f"{changed} verdicts changed. Saved rescored_summary.md and rescored_results.jsonl in {path.parent}")
    return 0


def aggregate(results_dir: Path) -> int:
    """Re-check every run_*/results.jsonl under results_dir and combine them per probe."""
    probes = build_probes()
    by_id = {p.id: p for p in probes}
    files = sorted(results_dir.glob("run_*/results.jsonl"))
    if not files:
        print(f"No run_*/results.jsonl files under {results_dir}", file=sys.stderr)
        return 1
    per_probe: dict[str, list[tuple[str, int, int]]] = defaultdict(list)  # id -> [(run, fails, n)]
    unclear: Counter = Counter()
    fail_types: dict[str, Counter] = defaultdict(Counter)  # id -> failure kind -> count
    for path in files:
        counts: dict[str, list[int]] = defaultdict(lambda: [0, 0])
        for line in path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            rec = json.loads(line)
            probe = by_id.get(rec["probe"])
            if probe is None or rec.get("status") == "error":
                continue
            replies = [[m["content"] for m in conv if m["role"] == "assistant"] for conv in rec["conversations"]]
            outcome = probe.check(replies)
            status = outcome.status
            if status == FAIL:
                # The part before ':' names the kind of failure; the rest quotes the reply.
                fail_types[probe.id][outcome.detail.split(":")[0].strip()] += 1
            counts[probe.id][0] += status == FAIL
            counts[probe.id][1] += 1
            unclear[probe.id] += status == UNCLEAR
        for pid, (fails, n) in counts.items():
            per_probe[pid].append((path.parent.name, fails, n))

    lines = ["# Aggregate results across runs", "",
             f"Runs combined: {', '.join(p.parent.name for p in files)}", "",
             "| Issue | Probe | Exact | Failed / total | Rate | Per run | Unclear | Failure types |",
             "|---|---|---|---|---|---|---|---|"]
    for p in probes:
        runs = per_probe.get(p.id)
        if not runs:
            continue
        fails, n = sum(r[1] for r in runs), sum(r[2] for r in runs)
        per = " · ".join(f"{f}/{k}" for _, f, k in runs)
        kinds = "; ".join(f"{c}× {k}" for k, c in fail_types[p.id].most_common(2)).replace("|", "/")
        lines.append(f"| {p.issue} | `{p.id}` | {'yes' if p.exact else ''} | {fails}/{n} | "
                     f"{fails / n:.0%} | {per} | {unclear[p.id]} | {kinds} |")
    markdown = "\n".join(lines) + "\n"
    (results_dir / "aggregate_summary.md").write_text(markdown, encoding="utf-8")
    print(markdown)
    print(f"Saved {results_dir / 'aggregate_summary.md'}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--runs", type=int, default=5, help="runs per probe (default 5)")
    parser.add_argument("--temperature", type=float, default=0.7)
    parser.add_argument("--seed", type=int, default=1234, help="base seed; run i uses seed+i")
    parser.add_argument("--workers", type=int, default=8, help="parallel requests")
    parser.add_argument("--issues", default="all", help="comma-separated issue numbers, or 'all'")
    parser.add_argument("--probes", default="", help="comma-separated probe ids to run (optional)")
    parser.add_argument("--out", default="data/results")
    parser.add_argument("--list", action="store_true", help="list probes and exit")
    parser.add_argument("--rescore", metavar="RESULTS_JSONL",
                        help="re-apply the current checks to a saved results.jsonl (no API calls)")
    parser.add_argument("--aggregate", metavar="RESULTS_DIR",
                        help="re-check and combine every run_*/results.jsonl in RESULTS_DIR (no API calls)")
    args = parser.parse_args(argv)

    if args.aggregate:
        return aggregate(Path(args.aggregate))
    if args.rescore:
        return rescore(Path(args.rescore))

    probes = build_probes()
    if args.issues != "all":
        wanted = {int(x) for x in args.issues.split(",") if x.strip()}
        probes = [p for p in probes if p.issue in wanted]
    if args.probes:
        wanted_ids = {x.strip() for x in args.probes.split(",") if x.strip()}
        probes = [p for p in probes if p.id in wanted_ids]

    if args.list:
        for p in probes:
            print(f"issue {p.issue}  {p.id:32s} {p.description}")
        return 0
    if not probes:
        print("No probes selected.", file=sys.stderr)
        return 1

    from .client import ApertusClient
    client = ApertusClient(temperature=args.temperature)

    started = datetime.datetime.now().isoformat(timespec="seconds")
    print(f"Running {len(probes)} probes x {args.runs} runs on {client.model} ({client.base_url})", flush=True)
    records = execute(probes, client, args.runs, args.seed, args.workers)
    finished = datetime.datetime.now().isoformat(timespec="seconds")

    rows = summarize(probes, records)
    meta = {"model": client.model, "base_url": client.base_url, "runs": args.runs,
            "temperature": args.temperature, "seed": args.seed,
            "started": started, "finished": finished, "seed_supported": client.use_seed}

    out_dir = Path(args.out) / f"run_{started.replace(':', '').replace('-', '')}"
    out_dir.mkdir(parents=True, exist_ok=True)
    with open(out_dir / "results.jsonl", "w", encoding="utf-8") as fh:
        for rec in records:
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
    with open(out_dir / "summary.csv", "w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)
    (out_dir / "meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    markdown = to_markdown(rows, meta)
    (out_dir / "summary.md").write_text(markdown, encoding="utf-8")
    (Path(args.out) / "latest_summary.md").write_text(markdown, encoding="utf-8")

    print("\n" + markdown)
    print(f"Saved transcripts and summary to {out_dir}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
