# quality-skills

Agent Skills ([agentskills.io](https://agentskills.io) format) for software quality work: reviewing and hardening tests, and gating pull requests with deterministic checks. Works with Claude Code, and with other agents that read `SKILL.md` folders.

| Skill | What it does |
|---|---|
| [junit-unslop](skills/junit-unslop/SKILL.md) | Finds and fixes AI-generated JUnit 5 / Mockito / AssertJ / Spring tests that verify nothing or break easily |
| [restassured-unslop](skills/restassured-unslop/SKILL.md) | Same for REST Assured API tests, including out-of-process black-box API test repos |
| [restassured-semgrep](skills/restassured-semgrep/SKILL.md) | Semgrep rule set (16 rules) for REST Assured tests, plus a PR workflow that checks only changed test files. Static: reads code, never calls the server |
| [restassured-index-source](skills/restassured-index-source/SKILL.md) | Finds the test files that reach REST Assured (through base classes, helpers or a wrapper library, with no import) and the assertion helpers, by parsing the source. No build. Feeds restassured-semgrep `--targets` / `--assert-helpers` |
| [restassured-index-jdeps](skills/restassured-index-jdeps/SKILL.md) | Same from compiled test classes with jdeps and javap. Needs a build; sees types from external test libraries |
| [openapi-contract-filter](skills/openapi-contract-filter/SKILL.md) | Wires the OpenAPI validator into REST Assured tests as one global filter, so every request and response is checked against the spec. Runtime: needs the spec and a running server |

The two unslop skills have three modes:

- **Fix mode** (default): find, fix, prove each fix with fault injection, report before/after.
- **Review mode**: read-only, diff-only, evidence-required findings in a fixed JSON format a PR bot can post. Advisory only. See `references/review-mode.md`.
- **CI gate**: deterministic regex rules + PMD on the lines a PR adds. `block` rules fail the check, `warn` rules annotate. No LLM decides pass or fail.

## Install

Copy a skill folder into your agent's skills folder, for example for Claude Code:

```bash
# per project
mkdir -p .claude/skills && cp -r skills/junit-unslop skills/restassured-unslop .claude/skills/
# or for your user
mkdir -p ~/.claude/skills && cp -r skills/junit-unslop ~/.claude/skills/
```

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
skills/restassured-index-source/tool/  Maven project for the JavaParser index jar (built on first use)
tests/selftest.sh         unslop gate self-test on fixtures (run by .github/workflows/selftest.yml)
tests/test_semgrep_gate.py direct Python unit tests for semgrep_gate.py (python3 -m unittest discover -s tests -p 'test_*.py')
tests/semgrep-selftest.sh Python unit tests + Semgrep rule tests + Semgrep PR gate on the same fixtures
tests/openapi-selftest.sh contract filter against a stub server (good, bad, no spec), REST Assured 5 and 7
tests/index-selftest.sh   both restassured-index tools on tests/index-sample, then the Semgrep gate with each index
tests/make-fixture-repo.sh builds the throwaway git repo (base branch + PR branch) the gate tests use
tests/fixtures/           base and PR versions of sample test files
tests/openapi-sample/     sample spec, stub server and Maven test project for the contract filter
tests/index-sample/       sample Maven test project (base class, helpers, generated test outside the build)
tests/expected/           expected findings per skill
```

To add a skill, create `skills/<new-name>/SKILL.md` and, if it has a gate, add fixtures and an expected file.
