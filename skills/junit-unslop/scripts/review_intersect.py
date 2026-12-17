#!/usr/bin/env python3
"""Filter LLM review-mode findings before a bot posts them.

An LLM review is not deterministic, so the bot runs review mode twice and keeps
only what survives every check below. Same inputs, same output.

  1. JSON:      each run's output must contain one review JSON object
                (a ```json fenced block or bare JSON).
  2. Twice:     a finding is kept only if both runs report the same
                (file, line, id).
  3. Evidence:  the finding's "evidence" must match the file's text at that
                line (whitespace-insensitive), otherwise it is dropped.
  4. Diff-only: with --base, the line must be an added line in base...HEAD.
  5. No dupes:  with --gate, findings on a line the deterministic gate already
                annotated are dropped (rule ids differ, e.g. PMD vs E1).

Usage:
  review_intersect.py run1.txt run2.txt [--base origin/main] [--gate gate.json]
                      [--format json|markdown] [--max 15]

Always exits 0 (advisory), except 2 for unreadable input. Dropped findings and
the reason are listed under "dropped" in JSON output.
"""
import argparse
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from unslop_gate import added_lines  # noqa: E402  (same folder)

SEVERITY_ORDER = {"high": 0, "medium": 1, "low": 2}
FENCE_RE = re.compile(r"```json\s*\n(.*?)\n```", re.DOTALL)


def load_review(path):
    with open(path, encoding="utf-8") as handle:
        text = handle.read()
    match = FENCE_RE.search(text)
    payload = match.group(1) if match else text
    try:
        data = json.loads(payload)
    except json.JSONDecodeError as error:
        print(f"review_intersect: {path}: no valid review JSON ({error})", file=sys.stderr)
        sys.exit(2)
    if not isinstance(data, dict) or not isinstance(data.get("findings"), list):
        print(f"review_intersect: {path}: JSON has no findings list", file=sys.stderr)
        sys.exit(2)
    return data


def key_of(finding):
    return (os.path.normpath(str(finding.get("file", ""))), int(finding.get("line", 0)), str(finding.get("id", "")))


def normalize(text):
    return re.sub(r"\s+", " ", text or "").strip()


def evidence_matches(finding):
    path, line, _ = key_of(finding)
    if not os.path.isfile(path) or line < 1:
        return False
    with open(path, encoding="utf-8", errors="replace") as handle:
        lines = handle.read().splitlines()
    if line > len(lines):
        return False
    evidence = normalize(finding.get("evidence", ""))
    return bool(evidence) and evidence in normalize(lines[line - 1])


def main():
    parser = argparse.ArgumentParser(description="Keep LLM review findings that two runs agree on and that cite real code.")
    parser.add_argument("first")
    parser.add_argument("second")
    parser.add_argument("--base", help="base ref; keep only findings on added lines")
    parser.add_argument("--gate", help="JSON from unslop_gate.py --format json; drop findings it already has")
    parser.add_argument("--format", choices=["json", "markdown"], default="json")
    parser.add_argument("--max", type=int, default=15, help="post at most this many findings")
    args = parser.parse_args()

    first = load_review(args.first)
    second = load_review(args.second)
    second_keys = {key_of(item) for item in second["findings"]}
    gate_keys = set()
    if args.gate:
        with open(args.gate, encoding="utf-8") as handle:
            gate_keys = {key_of(item)[:2] for item in json.load(handle).get("findings", [])}

    kept, dropped, added_cache = [], [], {}
    seen = set()
    for finding in first["findings"]:
        key = key_of(finding)
        reason = None
        if key in seen:
            reason = "duplicate in run 1"
        elif key not in second_keys:
            reason = "not reported by run 2"
        elif not evidence_matches(finding):
            reason = "evidence does not match the file at that line"
        elif args.base:
            if key[0] not in added_cache:
                added_cache[key[0]] = added_lines(args.base, key[0])
            if key[1] not in added_cache[key[0]]:
                reason = "line is not added in this diff"
        if reason is None and key[:2] in gate_keys:
            reason = "already reported by the deterministic gate"
        seen.add(key)
        if reason:
            dropped.append({"file": key[0], "line": key[1], "id": key[2], "reason": reason})
        else:
            kept.append(finding)

    kept.sort(key=lambda item: (SEVERITY_ORDER.get(item.get("severity"), 3), key_of(item)))
    overflow = kept[args.max:]
    kept = kept[:args.max]
    for finding in overflow:
        path, line, rule = key_of(finding)
        dropped.append({"file": path, "line": line, "id": rule, "reason": f"over the --max {args.max} limit"})

    if args.format == "json":
        print(json.dumps({"skill": first.get("skill"), "advisory": True, "findings": kept, "dropped": dropped},
                         ensure_ascii=False, indent=2))
    else:
        skill = first.get("skill", "unslop")
        print(f"### {skill} review (advisory, does not block)\n")
        if not kept:
            print("No findings that both review runs agreed on.")
        for item in kept:
            print(f"- **{item.get('severity', '?')} {item.get('id')}** `{item.get('file')}:{item.get('line')}` "
                  f"{item.get('smell', '')}")
            print(f"  - code: `{normalize(item.get('evidence'))}`")
            print(f"  - why: {item.get('why', '')}")
            if item.get("suggestion"):
                print(f"  - suggestion: {item['suggestion']}")
        print(f"\n_{len(kept)} kept, {len(dropped)} dropped (two runs, evidence and diff checks)._")
    return 0


if __name__ == "__main__":
    sys.exit(main())
