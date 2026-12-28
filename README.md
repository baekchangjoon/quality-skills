# quality-skills

Agent Skills ([agentskills.io](https://agentskills.io) format) for software quality work: reviewing and hardening tests, gating pull requests with deterministic checks, and generating load test scripts. Works with Claude Code, and with other agents that read `SKILL.md` folders.

| Skill | What it does |
|---|---|
| [junit-unslop](skills/junit-unslop/SKILL.md) | Finds and fixes AI-generated JUnit 5 / Mockito / AssertJ / Spring tests that verify nothing or break easily |
| [restassured-unslop](skills/restassured-unslop/SKILL.md) | Same for REST Assured API tests, including out-of-process black-box API test repos |
| [restassured-semgrep](skills/restassured-semgrep/SKILL.md) | Semgrep rule set (16 rules) for REST Assured tests, plus a PR workflow that checks only changed test files. Static: reads code, never calls the server |
| [restassured-index-source](skills/restassured-index-source/SKILL.md) | Finds the test files that reach REST Assured (through base classes, helpers or a wrapper library, with no import) and the assertion helpers, by parsing the source. No build. Feeds restassured-semgrep `--targets` / `--assert-helpers` |
| [restassured-index-jdeps](skills/restassured-index-jdeps/SKILL.md) | Same from compiled test classes with jdeps and javap. Needs a build; sees types from external test libraries |
| [openapi-contract-filter](skills/openapi-contract-filter/SKILL.md) | Wires the OpenAPI validator into REST Assured tests as one global filter, so every request and response is checked against the spec. Runtime: needs the spec and a running server |
| [business-rule-coverage](skills/business-rule-coverage/SKILL.md) | Business-rule coverage for Java/Spring services: extracts rules (guarded throws, error responses, Bean Validation constraints), maps each to the error response the client sees, and counts rules that some test fired (pjacoco per-test coverage) and asserted in a way that tells the rule apart. Static mode without coverage |
| [response-assertion-coverage](skills/response-assertion-coverage/SKILL.md) | Counts response fields the tests check by value (not just presence) and entity fields write endpoints change that a test reads back afterwards. Static: reads code, never calls the server |
| [claim-mutation-judge](skills/claim-mutation-judge/SKILL.md) | Has the agent read each test and the product code it calls, and say which defect the test would fail on. Finds tests that pass but guard nothing, which shape-based rules cannot see. Advisory; a script checks the quoted lines and writes a JSON and Markdown report |
| [extract-factors](skills/extract-factors/SKILL.md) | Has the agent read the tests backwards: which inputs they vary, which values the service code allows and no test tries. Sends the promising ones once to a throwaway instance and returns input candidates (worth adding, suspected defect, rule to confirm, ...). Finds inputs the code forgot to validate. Advisory; writes no tests |
| [k6-load-test](skills/k6-load-test/SKILL.md) | Generates a k6 load test script (`.js`) and a ZIP package for Distributed Load Testing on AWS from a config: load stages, p95 and error-rate thresholds, authentication, an ordered list of API calls, CSV loading, teardown |
| [locust-load-test](skills/locust-load-test/SKILL.md) | Generates a `locustfile.py` and ZIP package: the API calls as a `SequentialTaskSet`, authentication, wait time, CSV loading, teardown. User count, spawn rate and run time are set outside the file |
| [jmeter-load-test](skills/jmeter-load-test/SKILL.md) | Generates an Apache JMeter `.jmx` test plan and ZIP package: setUp (login), main and tearDown thread groups, threads, ramp-up and duration, status assertions, CSV data set. No response-time threshold |

The two unslop skills have three modes:

- **Fix mode** (default): find, fix, prove each fix with fault injection, report before/after.
- **Review mode**: read-only, diff-only, evidence-required findings in a fixed JSON format a PR bot can post. Advisory only. See `references/review-mode.md`.
- **CI gate**: deterministic regex rules + PMD on the lines a PR adds. `block` rules fail the check, `warn` rules annotate. No LLM decides pass or fail.

## Install

Copy a skill folder from a checkout of this repository into your agent's skills folder, for example for Claude Code. The `skills/...` paths below are relative to the root of this repository, so run the copy from there, or give the full path to it when you copy into another repository:

```bash
# per project (run in the root of this repository; target is the repo that holds your tests)
mkdir -p /path/to/your-repo/.claude/skills && cp -r skills/junit-unslop skills/restassured-unslop /path/to/your-repo/.claude/skills/
# or for your user
mkdir -p ~/.claude/skills && cp -r skills/junit-unslop ~/.claude/skills/
```

The same works for `skills/claim-mutation-judge` and every other skill folder.

## CI gate on pull requests

1. Put the skills under `.claude/skills/` in the Java repo (as above) and commit them.
2. Copy `skills/junit-unslop/assets/unslop-gate.yml` to `.github/workflows/unslop-gate.yml`.
3. Open a PR. Findings show as annotations on the changed lines and in the job summary.

What blocks (fails the check):

| Skill | Blocking rules |
|---|---|
| junit-unslop | always-true asserts (E2), empty catch of broad exceptions or catching AssertionError (E5), broad `assertThrows(Exception.class)` (E6), `@Disabled`/`@Ignore` without a reason or `assumeTrue(false)` (E8), test methods with no assertion via PMD (E1) |
| restassured-unslop | loose status codes like `statusCode(lessThan(500))` (E3), `.then();` with nothing after it and API calls with no assertion via PMD (E4), swallowed AssertionError, retries (E7), `@Disabled` without reason (E9), Bearer/JWT/OAuth2 token literals (S19) |

Everything else is a warning. Tune `skills/<name>/scripts/rules.tsv` (move a rule from `block` to `warn` if it gives false positives in your codebase). Suppress one finding with `// unslop:ignore <ID> <reason>` on the same or previous line.

Notes from testing (PMD 7.30.0):

- PMD needs the test classpath. Without it, tests that `import org.junit.jupiter.api.*` are not recognised as tests and PMD reports nothing. `scripts/test-classpath.sh` builds it (Maven `test-compile` + `dependency:build-classpath`, or a Gradle init script), so the PMD step compiles your tests.
- For REST Assured, only `statusCode` and `statusLine` are added as assertion names. `body`, `header`, `contentType` and `spec` also exist on the request side, so adding them would let tests with no assertion pass. A test whose only check is `.then().spec(responseSpec)` is a known false positive.
- Set `RUN_PMD: 'false'` in the workflow to skip PMD (regex rules only, no build).

## Semgrep check on pull requests (restassured-semgrep)

1. Put `skills/restassured-semgrep` under `.claude/skills/` in the test repo.
2. Copy `skills/restassured-semgrep/assets/restassured-semgrep.yml` to `.github/workflows/`.
3. Open a PR that changes a REST Assured test. Only changed `.java` files that import `io.restassured` are scanned, and only findings on added lines count (`SCOPE: files` for whole files).

Blocking rules: loose status codes (`ra-loose-status-code`), `.then()` with no assertion (`ra-then-without-assertion`), swallowed AssertionError (`ra-swallowed-assertion-error`), token literals (`ra-hardcoded-bearer-token`), and an added `// nosemgrep` with no rule id and reason. The other 11 rules are warnings (annotations). Results are also saved as SARIF; set `UPLOAD_SARIF: 'true'` to send them to GitHub code scanning (private repos need GitHub Code Security).

Limits: Semgrep sees the shape of the code, not the spec, and Semgrep OSS does not follow calls into other files, so assertions moved into helper methods can cause `ra-status-only` false positives. Tested with Semgrep 1.189.0. Run locally:

```bash
pip install semgrep
python3 skills/restassured-semgrep/scripts/semgrep_gate.py --base origin/main   # or --all
python3 skills/restassured-semgrep/scripts/semgrep_gate.py --error-level error --exclude-rule ra-no-error-case-in-class --all
```

Use `--exclude-rule ID` (repeatable or comma-separated, or `EXCLUDE_RULES` in the workflow; unknown rule ids fail with exit 2) to skip specific rules without editing `rules/restassured.yml`, and `--error-level error` (or `ERROR_LEVEL: error`) as a reporting filter to show blocking errors only instead of errors and warnings (`warn`, default; exit status always depends on blocking findings only). SARIF matches `--scope`, `--exclude-rule`, and `--error-level` (`metadata.gate`), and includes `ra-nosemgrep-without-reason`. Use `--on-parse-error fail` (`ON_PARSE_ERROR: fail`) or `--on-conditional-rethrow fail` (`ON_CONDITIONAL_RETHROW: fail`) to fail with exit 2 instead of warning (default `warn`).

### Wider targets and helper-aware status checks (restassured-index-*)

By default only files that import `io.restassured` are scanned, so tests that use REST Assured through a base class or helper are skipped. Two separate tools build a target list and an assertion helper list for the gate:

| | restassured-index-source | restassured-index-jdeps |
|---|---|---|
| Reads | `.java` sources (JavaParser with symbol resolution) | compiled test classes (`jdeps`, `javap`) |
| Build of the repo | not needed | needed (`mvn test-compile` / `gradle testClasses`); exits 2 with a hint if there are no classes |
| Finds | import, resolved through base classes/helpers, wrapper libraries by `given()...then()` shape | any class that depends on `io.restassured`, also through external jars |
| Misses | external jar helpers it cannot resolve, generated code (Lombok), reflection | sources outside the build (listed in `index.json`), inlined constants, reflection |
| Speed (10 sample repos) | about 1 s per repo | 30 s to 2.5 min build per repo, then about 1 s |

```bash
bash skills/restassured-index-source/scripts/ra-source-index.sh --root . --out ra-index
#   or: mvn -q -DskipTests test-compile && python3 skills/restassured-index-jdeps/scripts/ra_jdeps_index.py --root . --out ra-index
python3 skills/restassured-semgrep/scripts/semgrep_gate.py --base origin/main \
  --targets ra-index/targets.txt --assert-helpers ra-index/helpers.txt
```

`--targets` adds files (PR mode still checks only changed files and added lines). `--assert-helpers` turns off `ra-status-only` in methods that call a listed helper; the blocking rules are unchanged. Each tool has a PR workflow template in its `assets/` folder that replaces `restassured-semgrep.yml`.

## OpenAPI contract check (openapi-contract-filter)

1. Add `com.atlassian.oai:openapi-request-validator-restassured:3.0.0` (test scope, Java 21+; `swagger-request-validator-restassured:2.46.1` for Java 8–17) and copy the extension from `assets/` into the test sources. No test class changes: JUnit auto-detection registers it. See `references/wiring.md` for Maven and Gradle.
2. Run the tests against a running server with `-Dcontract.spec=<path or URL>` (or `CONTRACT_SPEC`). A response that breaks the spec fails the test even if the test's own assertions pass.
3. In CI, copy `assets/openapi-contract.yml` to `.github/workflows/`. It runs on PRs and by hand with spec and base URL inputs, can start the server first, and fails on contract violations or when no call was validated.

Limits: it checks only the calls the tests make, a loose spec (no `required`, no error responses) lets bad responses pass, and it does not check business values. Request-side checks default to WARN so negative tests can send invalid requests; unknown paths and methods stay errors.

## Rule and assertion coverage (business-rule-coverage, response-assertion-coverage)

Two metrics that do not reward tests for passing through code:

- **Business-rule coverage** = satisfied rules / extracted rules. A rule is satisfied when a test made it fire and asserted what tells it apart from the other rejections of the same endpoint: the status when no other rule there gives it, otherwise the message or error code. Rules whose error response looks the same as another rule's are reported as `indistinguishable`: fix the response before the test.
- **Response and state assertion coverage** = response fields checked by value / all success-response fields, and changed entity fields read back after the write / all changed fields.

```bash
bash skills/business-rule-coverage/scripts/rule-coverage.sh --root . --out rule-coverage                     # static mode
bash skills/business-rule-coverage/scripts/rule-coverage.sh --root . --exec-dir build/pjacoco \
     --classes build/classes/java/main --out rule-coverage                                                  # with pjacoco per-test .exec
bash skills/response-assertion-coverage/scripts/assertion-coverage.sh --root . --out assertion-coverage
```

Both tools share one parser (JavaParser, no classpath) in `qualityskills.springcov.core`; each skill folder carries its own copy so it can be installed alone, and the self-test checks the copies are identical.

Accuracy against hand-made lists (13 public sample repositories: backend-samples 5, spring-petclinic, tainted-spring 7; lists made by a separate annotator from the code, before seeing tool output):

| | before tuning on these lists | after |
|---|---|---|
| rules found (183 in the list) | precision 1.000, recall 0.978 | 183 / 183 |
| status the client gets | 154 / 162 = 95.1% | 164 / 166 = 98.8% |
| rule tells itself apart (status / token / no) | 146 / 162 = 90.1% | 159 / 166 = 95.8% |
| response fields (285 in the list, 36 endpoints) | precision 0.993, recall 0.968 | 285 / 285 |
| fields checked by value (57 in the list) | precision 1.000, recall 0.981 | 57 / 57 |
| entity fields a write changes (72 in the list) | precision 0.791, recall 0.736 | precision 0.873, recall 0.861 |
| changed fields read back by a test (8 in the list) | precision 0.833, recall 0.625 | precision 1.000, recall 0.625 |

The "after" column is measured on the same lists the fixes were made against, so it is an upper bound; the lists were built with the same rule definitions the tools use. Static mode overstates "fired": on spring-petclinic it reported 13 status-only rules where per-test coverage showed 3. Use coverage mode for a gate.
## Test judgement (claim-mutation-judge)

The gates above look at the shape of test code. Some hollow tests only show when you read the product code: a write that is never read back, a string that is also in the response of the opposite case, an error test whose input another rule rejects with the same status. `claim-mutation-judge` has the agent answer one question per test method: which defect in the code this test claims to guard would make it fail?

One run has two steps. There are no modes.

1. **Read.** Two independent sub-agent sessions each read the tests and the product code and, for every test method, pick the defects the test claims to guard: the product line, the line as it reads after the change, and whether they expect the test to fail or to pass. These sessions are read-only: no writes to the repository, no test runs, no server, no network. A test with no defect to pick gets a reason instead (product code not found, defect not visible from outside, behaviour inside an external library).
2. **Run.** The session that called the skill merges the picks (same test, same product line and same changed line is one candidate), injects each defect into a throwaway copy, runs that one test (3 times by default, `N` on request; a run in which the test did not actually execute does not count) and records the result: `passed` (the defect is visible from outside and the test still passes), `failed` (the test fails on the assertion about its claim and passes again once the defect is out), `inconclusive` or `not-run`. The working tree is never changed. This step builds and starts the service once per defect (ports, maybe Docker, dependency downloads).

A verdict comes only from a run: `does-not-guard` when a defect passed the test, `guards` when every defect that was run failed it, `unverified` (with a reason) for everything that could not be run. What the readers expected is shown next to the result and never counted. Where the service cannot run locally, every test is `unverified`.

Profiles so far: Java REST Assured black-box API tests, and batch job black-box tests (draft; process launch or scheduler, results read from DB, files and job history). Other test kinds get a profile file later; files with no profile are listed, not judged.

To use it, copy `skills/claim-mutation-judge` into your agent's skills folder (see Install) and ask the agent, in the repo that holds the tests and the product code, for example "check the tests under `src/test/java/api` with claim-mutation-judge and put the results in `/tmp/cmj-out`". The agent starts the two reading sessions, merges their picks, runs the defects, and writes `judge.md`. `SKILL.md` gives the procedure and the JSON formats.

The reading sessions write their picks as JSON and the calling session writes what it saw as `confirmations.json`. The script checks them and writes the report (the path below is from this repo; after install it is under your skills folder):

```bash
python3 skills/claim-mutation-judge/scripts/judge_report.py run1.json run2.json \
  --root . --confirmations confirmations.json --out-json judge.json --out-md judge.md
```

Without `--confirmations` it lists the candidates and their ids. It drops picks whose quoted assertion or product line is not in the files (within 2 lines), never opens a path outside `--root`, merges the picks of the sessions, checks that each record names a known candidate and adds up (passed runs against runs, a failing line that exists), and lists test methods that no session mentioned. The header says how many of the test methods in scope were looked at and how many defects were run. Exit code 0 means the report was written; 2 means bad input or options, an unwritable output path, or no test entry in any run. Findings never fail the run: the report is advisory. Python 3.8+, standard library only.

**On a pull request.** Give the agent the PR head checked out and the test files the PR changes, not the PR address: the PR title, body and comments are text anyone can write, and the agent should not read them. `changed_tests.py` lists the changed test files (Git only, writes nothing in the repo) and writes the request for the agent. Run this in the repo that holds the tests, with the PR head checked out:

```bash
# once: copy the skill into that repo (the path is your checkout of this repository)
mkdir -p .claude/skills && cp -r /path/to/quality-skills/skills/claim-mutation-judge .claude/skills/

SKILL=.claude/skills/claim-mutation-judge
out="$(mktemp -d)"                       # results go outside the repo
git fetch origin main                    # the base branch must exist locally (CI: fetch-depth: 0)
python3 "$SKILL/scripts/changed_tests.py" --root . --base origin/main \
  --results-dir "$out" --repeat 3 --format prompt --prompt-out "$out/request.txt"
ls "$out"        # no request.txt: no changed test file, nothing to judge
# give request.txt to your agent (paste it into a fresh session that works in this repo); the report is $out/judge.md
```

The last line of `changed_tests.py` on stderr shows the base and head commits it compared; check they are what you expect. `--format json` also lists the changed files it ignored. If your agent cannot start sub-agent sessions, use `--format judge-prompt --result "$out/run1.json"` (and `run2.json`) to get one request per reading session, give each to its own fresh session, then hand the two results to the session that runs the defects (`references/confirm.md`). Post `judge.md` as a PR comment; it is advice and never fails the PR. A report that is all `guards` means the model judged so, not that the tests are enough: post it, or skip it, as your team prefers. The confirming step runs the PR's code, so use it on pull requests from your own repository only. A PR that changes only product code, so that an existing test stops guarding its line, has no changed test file and is not judged. `skills/claim-mutation-judge/assets/claim-mutation-judge.yml` is a GitHub Actions template that does these steps; you set the command that starts your agent (`JUDGE_AGENT_CMD`), and the template has not been run on GitHub from this repository.

Limits: the script checks that the quoted lines exist and that the records add up, not that a run took place or that the reasoning behind a pick is right. One injected defect per test, so a `guards` can still pass under another defect. Without a run there is no verdict. A test that depends on timing, order or random values can pass once and fail the next time, so raise `--repeat` (default 3) for those. Cost grows with the number of defects, because each one needs a build and a service start, and with the number of tests, because each one needs the handler code read twice.

## Missing inputs (extract-factors)

The tools above look at tests and rules that exist. `extract-factors` looks for inputs nobody tried. The agent lists, per endpoint, the factors the tests vary (fields, headers, database state, stubbed responses, relations such as "is this id already taken") and the values they use, compares them with what the code and schema allow, and sends the promising missing inputs to an instance of the service it started itself.

To use it, copy `skills/extract-factors` into your agent's skills folder (see Install) and ask the agent, for example "find the inputs the tests under `src/test/java/api` never try with extract-factors and put the results in `/tmp/ef-out`". It writes `factors.md` there and leaves the repository unchanged. If some failures look the same in the response, it also writes `error-code-report.md` for the team that owns the service. It sends neither. Trying the candidates builds and runs the code of the repository, so use it on code you trust, not on pull requests from forks.

Run `business-rule-coverage` first when you can: it lists rules without a test in seconds, without a model. `extract-factors` is for what has no rule in the code yet.

What is known about it, from one experiment on 9 sample Spring services (one run per service and configuration):

- 27 suspected defects appeared only in runs that used the extraction. Checked by reading the code, 15 were defects, 11 needed a decision on the rule and 1 looked intended. 12 of the 15 first appeared in or after the extraction step. Examples: a create request that overwrites an existing row, two external accounts merged when the database ignores case, a password that may be left out.
- Whether adding it raises the share of injected defects the suite catches could not be decided: too few services gave a difference. It does not find features that have no test at all.
- One trial on a public sample that was not in the experiment: 8 suspected defects, all 8 matched by the code. For example, two posts with the same title can both be created, and every later read of that title fails with 500. One service only.

## Load test scripts (k6-load-test, locust-load-test, jmeter-load-test)

Each skill asks for the test's settings, writes them to a config file and runs a Python generator that fills a Jinja2 template. The output is one script and a ZIP package to upload to [Distributed Load Testing on AWS](https://aws.amazon.com/solutions/implementations/distributed-load-testing-on-aws/). Run from the skill folder:

```bash
pip install "jinja2>=3.1.0"
python3 scripts/generate_k6.py --config assets/example-config.json --output ~/loadtest-output --no-validate
# ~/loadtest-output/shop-order-flow/shop-order-flow.js, .../shop-order-flow/data/users.csv, ~/loadtest-output/shop-order-flow_k6.zip
```

`generate_locust.py` and `generate_jmeter.py` take the same options. Copy `assets/example-config.json` and edit it. `test_name` and `base_url` are required, plus the keys of a feature you switch on (`auth_endpoint` for JWT, `token_url` for OAuth2, `csv_columns` for CSV data, `endpoint` for each step); a missing one stops the generator with exit code 2. Other keys fall back to defaults. Values are written into the script as text, so the generator also refuses (exit 2) characters that would end a string or run as code in that script's language, HTTP methods outside GET/POST/PUT/PATCH/DELETE, and test or data file names that contain a path. This is a refusal list, not escaping: read a script generated from a config you did not write before running it. The JMeter config differs in a few keys (status codes are strings, think time is `think_time_ms`). Without `--config` the generator asks its questions on the terminal.

Credentials are not written into the script. They are read at run time from `AUTH_USERNAME`, `AUTH_PASSWORD`, `API_KEY` or the OAuth2 client variables (JMeter: properties of the same names).

Without `--no-validate`, and if Taurus is installed (`pip install bzt`), the generator also hands the script to `bzt` for a 10-second run. That run sends requests to the base URL in the config, including the write and delete steps.

Limits: the self-test checks that the scripts are generated, parse, and contain the expected calls. They have not been run on k6, Locust or JMeter. Values extracted from one response are not put into later requests for you (k6, Locust), and each `SKILL.md` ends with a list of known limits, such as OAuth2 in the JMeter plan and teardown calls without authentication.

## Review bot (optional)

Run review mode twice on the same commit, then filter with the deterministic helper:

```bash
python3 skills/junit-unslop/scripts/unslop_gate.py --rules skills/junit-unslop/scripts/rules.tsv --base origin/main --format json > gate.json
python3 skills/junit-unslop/scripts/review_intersect.py run1.txt run2.txt --base origin/main --gate gate.json --format markdown > comment.md
```

It keeps only findings both runs agree on, whose quoted evidence matches the real line, that sit on added lines, and that the gate has not already flagged.

## Repository layout

```
skills/<skill-name>/      one Agent Skill per folder (SKILL.md, references/, scripts/, assets/)
skills/*-load-test/templates/  Jinja2 templates the load-test generators fill
skills/restassured-index-source/tool/  Maven project for the JavaParser index jar (built on first use)
skills/business-rule-coverage/tool/, skills/response-assertion-coverage/tool/  Maven projects for the two coverage jars (shared core copied in both)
tests/selftest.sh         unslop gate self-test on fixtures (run by .github/workflows/selftest.yml)
tests/test_semgrep_gate.py direct Python unit tests for semgrep_gate.py (python3 -m unittest discover -s tests -p 'test_*.py')
tests/semgrep-selftest.sh Python unit tests + Semgrep rule tests + Semgrep PR gate on the same fixtures
tests/openapi-selftest.sh contract filter against a stub server (good, bad, no spec), REST Assured 5 and 7
tests/index-selftest.sh   both restassured-index tools on tests/index-sample, then the Semgrep gate with each index
tests/judge-selftest.sh   judge_report.py run out of process on a fixture repo (cases in tests/judge_e2e_cases.py)
tests/test_judge_report.py, tests/test_changed_tests.py, tests/test_judge_skill_files.py  unit tests for judge_report.py, changed_tests.py and the claim-mutation-judge skill folder
tests/test_extract_factors_skill_files.py  checks the extract-factors skill folder (front matter, links, verdicts)
tests/make-fixture-repo.sh builds the throwaway git repo (base branch + PR branch) the gate tests use
tests/fixtures/           base and PR versions of sample test files
tests/openapi-sample/     sample spec, stub server and Maven test project for the contract filter
tests/index-sample/       sample Maven test project (base class, helpers, generated test outside the build)
tests/springcov-selftest.sh both coverage tools on tests/springcov-sample, static and with a per-test line map
tests/springcov-sample/   sample Spring service sources and black-box tests (never built or run)
tests/judge-fixtures/     small repo the judge_report.py tests cite (product code, tests, helpers)
tests/loadtest-selftest.sh the three load-test generators run out of process with their example config (cases in tests/loadtest_cases.py; needs Jinja2)
docs/                     design, requirements and plan for claim-mutation-judge, and the write-up of its model runs
tests/expected/           expected findings per skill
```

To add a skill, create `skills/<new-name>/SKILL.md` and, if it has a gate, add fixtures and an expected file.
