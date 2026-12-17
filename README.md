# quality-skills

Agent Skills ([agentskills.io](https://agentskills.io) format) for software quality work: reviewing and hardening tests, and gating pull requests with deterministic checks. Works with Claude Code, and with other agents that read `SKILL.md` folders.

| Skill | What it does |
|---|---|
| [junit-unslop](skills/junit-unslop/SKILL.md) | Finds and fixes AI-generated JUnit 5 / Mockito / AssertJ / Spring tests that verify nothing or break easily |
| [restassured-unslop](skills/restassured-unslop/SKILL.md) | Same for REST Assured API tests, including out-of-process black-box API test repos |

Each skill has three modes:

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
tests/selftest.sh         gate self-test on fixtures (run by .github/workflows/selftest.yml)
tests/fixtures/           base and PR versions of sample test files
tests/expected/           expected findings per skill
```

To add a skill, create `skills/<new-name>/SKILL.md` and, if it has a gate, add fixtures and an expected file.
