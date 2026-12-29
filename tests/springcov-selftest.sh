#!/usr/bin/env bash
# Self-test for business-rule-coverage and response-assertion-coverage (Java 17+, Maven, Python 3).
# Uses the sample in tests/springcov-sample (sources only, never built or run).
# 1. The shared core (qualityskills.springcov.core) is identical in both skills.
# 2. business-rule-coverage in static mode and with the per-test line coverage in coverage-lines.json.
# 3. response-assertion-coverage.
# 4. Exit codes: --min-ratio not met -> 1, bad option -> 2.
# Results are compared with tests/expected/springcov-*.txt.
# Usage: bash tests/springcov-selftest.sh [--update]
set -euo pipefail
root="$(cd "$(dirname "$0")/.." && pwd)"
sample="$root/tests/springcov-sample"
rules="$root/skills/business-rule-coverage"
asserts="$root/skills/response-assertion-coverage"
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT
status=0
[ "${1:-}" = "--update" ] && UPDATE=1

check() {  # name actual
  local expected="$root/tests/expected/$1.txt"
  if [ "${UPDATE:-}" = 1 ]; then
    cp "$2" "$expected"; echo "updated $expected"
  elif diff -u "$expected" "$2"; then
    echo "ok   $1 ($(wc -l < "$2") lines)"
  else
    echo "FAIL $1"; status=1
  fi
}

echo "== shared core is the same in both skills"
if diff -r "$rules/tool/src/main/java/qualityskills/springcov/core" "$asserts/tool/src/main/java/qualityskills/springcov/core"; then
  echo "ok   core identical"
else
  echo "FAIL core differs: copy skills/business-rule-coverage/tool/src/main/java/qualityskills/springcov/core to the other skill"; status=1
fi

summarize_rules() {
  python3 - "$1" <<'PY'
import json, sys
d = json.load(open(sys.argv[1]))
s = d["summary"]
print("mode", d["mode"], "rules", s["rules"], "in_scope", s["in_scope"], "satisfied", s["satisfied"])
for r in d["rules"]:
    print(r["file"].split("/")[-1] + ":" + str(r["line"]), r["kind"], r["exception"], r["status"], r["distinguishable"],
          "visible=" + "|".join(r["visible_tokens"]), "->", r["verdict"],
          "fired=" + ",".join(x.split("#")[-1] for x in r["fired_by"]),
          "by=" + ",".join(x.split("#")[-1] for x in r["distinguished_by"] or r["status_asserted_by"]))
PY
}

echo "== business-rule-coverage, static mode"
bash "$rules/scripts/rule-coverage.sh" --root "$sample" --out "$work/static" --quiet
summarize_rules "$work/static/rules.json" > "$work/static.txt"
check springcov-rules-static "$work/static.txt"

echo "== an installed skill's own sources are not the service's"
cp -r "$sample" "$work/installed"
mkdir -p "$work/installed/.claude/skills/tool/src/main/java"
echo 'class Tool { void run(int n) { if (n < 0) { throw new IllegalStateException("tool"); } } }' \
  > "$work/installed/.claude/skills/tool/src/main/java/Tool.java"
bash "$rules/scripts/rule-coverage.sh" --root "$work/installed" --out "$work/hidden" --quiet
summarize_rules "$work/hidden/rules.json" > "$work/hidden.txt"
check springcov-rules-static "$work/hidden.txt"

echo "== business-rule-coverage, coverage mode (lines json)"
bash "$rules/scripts/rule-coverage.sh" --root "$sample" --lines-json "$sample/coverage-lines.json" --out "$work/cov" --quiet
summarize_rules "$work/cov/rules.json" > "$work/cov.txt"
check springcov-rules-coverage "$work/cov.txt"

# JaCoCo XML reports made from the same per-test lines, so the result must equal the lines-json run.
# "plain" carries the DOCTYPE JaCoCo writes (its report.dtd is not on disk). "hostile" adds external
# entities to two reports: a parameter entity whose file is missing (opening it stops the tool) and a
# general entity whose file would add a covered line (OrderController:28 for the quantity test).
# Neither may be opened, so the result must not change.
make_xml_dir() {  # out_dir hostile(0|1)
  python3 - "$sample/coverage-lines.json" "$1" "$2" <<'PY'
import json, os, sys
lines_by_test, out_dir, hostile = json.load(open(sys.argv[1])), sys.argv[2], sys.argv[3] == "1"
os.makedirs(os.path.join(out_dir, "reports"))
JACOCO = '<!DOCTYPE report PUBLIC "-//JACOCO//DTD Report 1.1//EN" "report.dtd">'
GENERAL = '<!DOCTYPE report [<!ENTITY extra SYSTEM "../outside/extra-coverage.ent">]>'
PARAMETER = '<!DOCTYPE report [<!ENTITY % remote SYSTEM "../outside/missing-params.dtd"> %remote;]>'
if hostile:
    os.makedirs(os.path.join(out_dir, "outside"))
    with open(os.path.join(out_dir, "outside", "extra-coverage.ent"), "w") as handle:
        handle.write('<package name="sample/shop"><sourcefile name="OrderController.java">'
                     '<line nr="28" mi="0" ci="3" mb="0" cb="0"/></sourcefile></package>')
for number, (test_id, files) in enumerate(sorted(lines_by_test.items())):
    doctype, reference = JACOCO, ""
    if hostile and test_id.endswith("#quantityOverLimitIsRejectedWithItsCode"):
        doctype, reference = GENERAL, "&extra;"
    elif hostile and number == 0:
        doctype = PARAMETER
    packages = {}
    for path, lines in files.items():
        package, name = path.rsplit("/", 1)
        packages.setdefault(package, []).append((name, lines))
    body = "".join(
        '<package name="%s">%s</package>' % (package, "".join(
            '<sourcefile name="%s">%s</sourcefile>' % (name, "".join(
                '<line nr="%d" mi="0" ci="3" mb="0" cb="0"/>' % line for line in lines))
            for name, lines in sources))
        for package, sources in sorted(packages.items()))
    with open(os.path.join(out_dir, "reports", test_id + ".xml"), "w") as handle:
        handle.write('<?xml version="1.0" encoding="UTF-8" standalone="no"?>\n%s\n<report name="t">%s%s</report>\n'
                     % (doctype, reference, body))
PY
}

echo "== business-rule-coverage, coverage mode (JaCoCo xml dir)"
make_xml_dir "$work/xml-plain" 0
bash "$rules/scripts/rule-coverage.sh" --root "$sample" --xml-dir "$work/xml-plain/reports" --out "$work/xml" --quiet
summarize_rules "$work/xml/rules.json" > "$work/xml.txt"
check springcov-rules-coverage "$work/xml.txt"

echo "== business-rule-coverage, xml dir with external entities (must not be opened)"
make_xml_dir "$work/xml-hostile" 1
if bash "$rules/scripts/rule-coverage.sh" --root "$sample" --xml-dir "$work/xml-hostile/reports" --out "$work/xmlh" --quiet; then
  summarize_rules "$work/xmlh/rules.json" > "$work/xmlh.txt"
  check springcov-rules-coverage "$work/xmlh.txt"
else
  echo "FAIL xml dir with external entities: the tool stopped"; status=1
fi

# Same check over HTTP: a server on a free local port counts what the tool asks for. The server lives
# inside this python process, so it is gone when the check ends, whatever the outcome.
echo "== business-rule-coverage, xml dir naming http addresses (must send no request)"
if python3 - "$rules/scripts/rule-coverage.sh" "$sample" "$work/xml-http" <<'PY'
import http.server, os, subprocess, sys, threading, urllib.request
script, sample, work = sys.argv[1:]
requests = []

class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        requests.append(self.path)
        self.send_response(200)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def log_message(self, *args):
        pass

server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
threading.Thread(target=server.serve_forever, daemon=True).start()
base = "http://127.0.0.1:%d" % server.server_address[1]
urllib.request.build_opener(urllib.request.ProxyHandler({})).open(base + "/control", timeout=10).close()
if requests != ["/control"]:
    sys.exit("FAIL http: the test server did not record its control request")
reports = {
    "external-dtd": ('<!DOCTYPE report SYSTEM "%s/external-dtd">' % base, ""),
    "general": ('<!DOCTYPE report [<!ENTITY e SYSTEM "%s/general">]>' % base, "&e;"),
    "parameter": ('<!DOCTYPE report [<!ENTITY %% p SYSTEM "%s/parameter"> %%p;]>' % base, ""),
}
failed = False
for name, (doctype, body) in reports.items():
    folder = os.path.join(work, name)
    os.makedirs(folder)
    with open(os.path.join(folder, "T#t.xml"), "w") as handle:
        handle.write('<?xml version="1.0"?>\n%s\n<report name="t">%s</report>\n' % (doctype, body))
    del requests[:]
    code = subprocess.call(["bash", script, "--root", sample, "--xml-dir", folder,
                            "--out", os.path.join(work, name + "-out"), "--quiet"], timeout=120)
    ok = code == 0 and not requests
    failed = failed or not ok
    print("%s http %s: exit %d, requests %s" % ("ok  " if ok else "FAIL", name, code, requests))
server.shutdown()
sys.exit(1 if failed else 0)
PY
then :; else status=1; fi

echo "== response-assertion-coverage"
bash "$asserts/scripts/assertion-coverage.sh" --root "$sample" --out "$work/assert" --quiet
python3 - "$work/assert/assertion-coverage.json" > "$work/assert.txt" <<'PY'
import json, sys
d = json.load(open(sys.argv[1]))
s = d["summary"]
print("response", s["response_fields_value"], "/", s["response_fields"], "db", s["write_endpoints_read_back"], "/", s["write_endpoints"],
      "changed", s["changed_fields_verified"], "/", s["changed_fields"])
for e in d["endpoints"]:
    print(e["endpoint"], e["body_type"], " ".join(f"{k}={v}" for k, v in e["fields"].items()))
    if "db" in e:
        print("  db changes", json.dumps(e["db"]["changes"], sort_keys=True), "verified", json.dumps(e["db"]["verified"], sort_keys=True))
PY
check springcov-assertions "$work/assert.txt"

echo "== exit codes"
set +e
bash "$rules/scripts/rule-coverage.sh" --root "$sample" --out "$work/gate" --quiet --min-ratio 0.9; c1=$?
bash "$asserts/scripts/assertion-coverage.sh" --root "$sample" --out "$work/gate2" --quiet --min-db-ratio 0.9; c2=$?
bash "$rules/scripts/rule-coverage.sh" --no-such-option > /dev/null 2>&1; c3=$?
set -e
if [ "$c1" = 1 ] && [ "$c2" = 1 ] && [ "$c3" = 2 ]; then echo "ok   exit codes (1, 1, 2)"; else echo "FAIL exit codes: $c1 $c2 $c3"; status=1; fi

exit $status
