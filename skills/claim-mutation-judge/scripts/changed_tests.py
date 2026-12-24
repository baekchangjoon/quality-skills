#!/usr/bin/env python3
"""List the test files a pull request changes, as the scope for claim-mutation-judge.

Runs `git diff` between a base ref and a head ref (default HEAD) and keeps the added,
copied, modified and renamed files that contain test methods. Changed files that
have no test method (helpers, base classes) are listed apart: the judge reads them
when it follows an assertion, but does not judge them. Deleted files are left out.

The script reads the repository with git only. It does not run the tests, use the
network or write any file. Python 3.8+, standard library only.

    python3 changed_tests.py --root . --base origin/main
    python3 changed_tests.py --root . --base origin/main --format json

Output, one path per line (default), JSON with `files`, `helpers`, `skipped`,
`base`, `head`, `prompt` (the request for the agent that runs the whole check,
which then starts the judging sessions itself) or `judge-prompt` (the request
for one judging session, for scripts that start the sessions). See SKILL.md,
"PR에서 쓸 때". The paths are relative to --root. Exit 0 also when no test file
changed (the list is empty). Exit 2 on bad input: not a git repository or an
unknown ref.
"""
import argparse
import json
import os
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import judge_report as jr  # noqa: E402  (same folder)

MAX_FILE_BYTES = 2_000_000


def git(root, *args):
    """stdout of a git command. Raises RuntimeError with git's message on failure."""
    done = subprocess.run(["git", "-C", root] + list(args), stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE, universal_newlines=True)
    if done.returncode != 0:
        raise RuntimeError(done.stderr.strip() or "git %s failed" % args[0])
    return done.stdout


def check_ref(root, ref, name):
    if not ref or ref.startswith("-"):
        raise RuntimeError("%s is not a usable ref: %r" % (name, ref))
    try:
        git(root, "rev-parse", "--verify", "--quiet", ref + "^{commit}")
    except RuntimeError:
        raise RuntimeError("%s ref not found: %s (fetch it first, for example with "
                           "`git fetch origin <branch>` or `fetch-depth: 0` in CI)" % (name, ref))


def changed_files(root, base, head):
    """Paths added, copied, modified or renamed between the merge base of base and head, and head."""
    out = git(root, "diff", "--name-only", "--diff-filter=ACMR", "-z", "%s...%s" % (base, head), "--")
    return sorted(item for item in out.split("\0") if item)


def classify(root, paths):
    files, helpers, skipped = [], [], []
    for path in paths:
        extension = os.path.splitext(path)[1]
        full = os.path.join(root, path)
        if jr.find_test_methods("", extension) is None:
            skipped.append({"file": path, "reason": "no profile for %s files" % (extension or "this kind of")})
            continue
        if not os.path.isfile(full):
            skipped.append({"file": path, "reason": "not a file in the working tree (submodule or symlink?)"})
            continue
        if os.path.getsize(full) > MAX_FILE_BYTES:
            skipped.append({"file": path, "reason": "larger than %d bytes" % MAX_FILE_BYTES})
            continue
        with open(full, encoding="utf-8", errors="replace") as handle:
            source = handle.read()
        if jr.find_test_methods(source, extension):
            files.append(path)
        elif any(part in jr.TEST_DIR_NAMES for part in path.split("/")[:-1]):
            helpers.append(path)
        # a source file outside test folders with no test method is product code: not listed
    return files, helpers, skipped


JUDGE_PROMPT = """claim-mutation-judge 스킬로 테스트마다 넣어 볼 결함을 고른다(읽기 세션: 읽기만 한다). 스킬 폴더는 {skill_dir} 이다. SKILL.md의 "읽기 세션의 절차"와, 파일에 맞는 references/profile-*.md를 먼저 읽고 그대로 따른다.

대상 저장소 루트: {root}
범위 파일(루트 기준):
{files}
{helpers}결과 JSON 하나를 {result} 에 쓴다.

규칙: 대상 저장소 안에는 아무것도 쓰지 않는다. 테스트를 돌리지 않고, 서비스를 띄우지 않고, 네트워크를 쓰지 않는다. PR 제목, 본문, 커밋 메시지, 코멘트는 읽지 않는다. 만드는 파일은 결과 JSON 하나뿐이다. 끝나면 쓴 경로와 후보 결함 개수만 한 줄로 답한다.
"""

RUN_PROMPT = """claim-mutation-judge 스킬로 이 저장소의 테스트를 검증한다. 스킬 폴더는 {skill_dir} 이다. SKILL.md를 먼저 읽고 "진행 순서"를 그대로 따른다.

대상 저장소 루트: {root}
범위 파일(루트 기준):
{files}
{helpers}결과 폴더(저장소 밖): {results_dir}
확인 반복 횟수: {repeat} (결함마다 이만큼 돌린다)

규칙: 읽기는 서로 독립인 서브에이전트 세션 2개에 맡긴다. 결함을 넣고 테스트를 돌려 확인하는 것은 이 세션이 직접 한다. PR 제목, 본문, 커밋 메시지, 코멘트는 읽지 않는다. 결과 폴더 밖에는 대상 저장소의 사본 외에 아무것도 남기지 않는다. 끝나면 보고서 경로와 판정별 개수만 한 줄로 답한다.
"""


def _lists(files, helpers):
    helper_block = ""
    if helpers:
        helper_block = ("도우미 파일(범위 아님, 단언을 따라갈 때만 읽는다):\n"
                        + "\n".join("- " + item for item in helpers) + "\n")
    return "\n".join("- " + item for item in files), helper_block


def render_judge_prompt(root, skill_dir, result, files, helpers):
    file_block, helper_block = _lists(files, helpers)
    return JUDGE_PROMPT.format(skill_dir=skill_dir, root=root, result=result, files=file_block, helpers=helper_block)


def render_run_prompt(root, skill_dir, results_dir, repeat, files, helpers):
    file_block, helper_block = _lists(files, helpers)
    return RUN_PROMPT.format(skill_dir=skill_dir, root=root, results_dir=results_dir, repeat=repeat,
                             files=file_block, helpers=helper_block)


def short(root, ref):
    try:
        return git(root, "rev-parse", "--short", ref + "^{commit}").strip()
    except RuntimeError:
        return ref


def main(argv=None):
    parser = argparse.ArgumentParser(description="List the test files a pull request changes.")
    parser.add_argument("--root", default=".", help="repository root (default: current folder)")
    parser.add_argument("--base", required=True, help="base ref, for example origin/main")
    parser.add_argument("--head", default="HEAD", help="head ref (default: HEAD)")
    parser.add_argument("--format", choices=("lines", "json", "prompt", "judge-prompt"), default="lines")
    parser.add_argument("--skill-dir", default=os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                        help="skill folder named in the prompt (default: the folder this script is in)")
    parser.add_argument("--result", default="run.json",
                        help="path a judging session is told to write its result JSON to; only named in the "
                             "prompt, this script writes nothing there (--format judge-prompt)")
    parser.add_argument("--results-dir", default=os.path.join(tempfile.gettempdir(), "claim-mutation-judge"),
                        help="folder outside the repository for the results and the report (--format prompt)")
    parser.add_argument("--repeat", type=int, default=3,
                        help="how many times the confirming run repeats each test, default 3 (--format prompt)")
    parser.add_argument("--prompt-out", help="write the prompt to this file instead of stdout (the prompt formats). "
                        "The file is created only when there is something to judge, so a missing file never "
                        "means an error: the exit code and the last line on stderr say which")
    args = parser.parse_args(argv)
    if args.repeat < 1:
        parser.error("--repeat must be 1 or more")
    root = os.path.abspath(args.root)
    try:
        if git(root, "rev-parse", "--is-inside-work-tree").strip() != "true":
            raise RuntimeError("not inside a git work tree: %s" % root)
        check_ref(root, args.base, "base")
        check_ref(root, args.head, "head")
        top = git(root, "rev-parse", "--show-toplevel").strip()
        if os.path.realpath(top) != os.path.realpath(root):
            raise RuntimeError("--root must be the repository root (git says it is %s)" % top)
        paths = changed_files(root, args.base, args.head)
    except RuntimeError as error:
        print("changed_tests: %s" % error, file=sys.stderr)
        return 2
    files, helpers, skipped = classify(root, paths)
    if args.format == "json":
        json.dump({"base": args.base, "head": args.head, "files": files, "helpers": helpers,
                   "skipped": skipped}, sys.stdout, ensure_ascii=False, indent=2)
        print()
    elif args.format in ("prompt", "judge-prompt"):
        if files:
            if args.format == "prompt":
                text = render_run_prompt(root, args.skill_dir, args.results_dir, args.repeat, files, helpers)
            else:
                text = render_judge_prompt(root, args.skill_dir, args.result, files, helpers)
            if args.prompt_out:
                with open(args.prompt_out, "w", encoding="utf-8") as handle:
                    handle.write(text)
            else:
                sys.stdout.write(text)
    else:
        for path in files:
            print(path)
    print("changed_tests: %d test file(s), %d helper file(s), %d other changed file(s) ignored (%s...%s)"
          % (len(files), len(helpers), len(skipped), short(root, args.base), short(root, args.head)), file=sys.stderr)
    if not files:
        print("changed_tests: no changed test file, nothing to judge", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
