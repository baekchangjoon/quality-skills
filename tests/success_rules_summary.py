#!/usr/bin/env python3
"""Prints success-rules.json as short lines for the self-tests. Usage: success_rules_summary.py FILE [--where]

--where prints only the places and conditions, to compare two engines on the same code."""
import json
import sys

data = json.load(open(sys.argv[1], encoding="utf-8"))
if "--where" in sys.argv:
    for rule in data["rules"]:
        print(rule["group"], rule["id"], ",".join(rule["effects"]))
    sys.exit(0)
summary = data["summary"]
print("engine", data["engine"], "mode", data["mode"], " ".join(f"{key}={value}" for key, value in summary.items()))
for place in data["skipped"]:
    print("skipped", place["file"], place["method"], place["reason"])
for rule in data["rules"]:
    print(rule["group"], rule["id"].split("/")[-1], rule["kind"], "|", rule["condition"], "|", ",".join(rule["effects"]), "->", rule["verdict"],
          "satisfied_by=" + ",".join(sorted({x.split(" @ ")[0].split("#")[-1] for x in rule["satisfied_by"]})))
