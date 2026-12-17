#!/usr/bin/env python3
"""Find REST Assured test files from compiled test classes (jdeps + javap).

Reads the test classes a build already produced (Maven target/test-classes, Gradle
build/classes/java/test), asks jdeps which classes depend on io.restassured, and maps them
back to source files. Because it reads bytecode, it also sees REST Assured types that come in
through a helper's return value or a base class, with no import in the test file.

Outputs in --out:
  targets.txt   source files to check, one per line, relative to --root
  helpers.txt   names of assertion helpers (methods that check a response they are given)
  index.json    the same with reasons, plus sources without classes and stale classes

Exit codes: 0 ok, 2 no compiled test classes found or a tool error.

Usage:
  mvn -q test-compile            # or: ./gradlew testClasses
  python3 ra_jdeps_index.py --root . --out ra-index
  python3 ra_jdeps_index.py --classes build/classes/java/test --out ra-index --include-indirect
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys

VERSION = "1.0.0"
SKIP_DIRS = {".git", "node_modules", ".gradle", ".idea", "target", "build", "out"}
RA_PREFIX = "io.restassured."
JDEPS_LINE = re.compile(r"^\s+(\S+)\s+->\s+(\S+)(?:\s+(.*))?$")
PACKAGE = re.compile(r"^\s*package\s+([\w.]+)\s*;", re.M)

# javap -v -p -c parsing
DESCRIPTOR = re.compile(r"^    descriptor: \((.*)\)(.+)$")
FLAGS = re.compile(r"^    flags: (.*)$")
INVOKE = re.compile(r"\binvoke(?:virtual|interface|static|special)\s+#\d+(?:,\s*\d+)?\s+"
                    r"// (?:Interface)?Method (?:([\w/$]+)\.)?\"?([\w$<>]+)\"?:(\S+)")
LOAD = re.compile(r"\b[ailfd]load(?:_(\d)|\s+(\d+))\b")
ANNOTATION_TYPE = re.compile(r"^\s+([\w.$]+)(?:\(|$)")
TEST_ANNOTATIONS = {
    "Test", "ParameterizedTest", "RepeatedTest", "TestFactory", "TestTemplate",
    "BeforeEach", "AfterEach", "BeforeAll", "AfterAll", "Before", "After",
    "BeforeClass", "AfterClass",
}
RESPONSE_TYPES = {
    "io/restassured/response/Response", "io/restassured/response/ValidatableResponse",
    "io/restassured/response/ValidatableResponseOptions", "io/restassured/response/ExtractableResponse",
    "io/restassured/response/ResponseBody", "io/restassured/response/ResponseBodyExtractionOptions",
    "io/restassured/response/ResponseOptions", "io/restassured/path/json/JsonPath",
}
RESPONSE_CHECKS = {
    "body", "spec", "jsonPath", "extract", "path", "as", "getBody", "asString", "xmlPath",
    "getHeader", "header", "contentType", "rootPath",
}
ASSERT_OWNERS = (
    "org/hamcrest/MatcherAssert", "org/junit/jupiter/api/Assertions", "org/junit/Assert",
    "org/assertj/core/api/", "org/testng/Assert", "com/google/common/truth/",
    "net/javacrumbs/jsonunit/",
)


def walk_files(root, suffix):
    for current, dirs, files in os.walk(root):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS and not d.startswith(".")]
        for name in files:
            if name.endswith(suffix):
                yield os.path.join(current, name)


def find_class_dirs(root, include_main):
    endings = [("target", "test-classes"), ("build", "classes", "java", "test")]
    if include_main:
        endings += [("target", "classes"), ("build", "classes", "java", "main")]
    found = []
    for current, dirs, _ in os.walk(root):
        dirs[:] = [d for d in dirs if d not in (".git", "node_modules", ".gradle", "src")]
        parts = tuple(os.path.normpath(current).split(os.sep))
        if any(parts[-len(e):] == e for e in endings):
            found.append(current)
            dirs[:] = []
    return sorted(found)


def run(cmd):
    try:
        result = subprocess.run(cmd, capture_output=True, text=True)
    except FileNotFoundError:
        sys.stderr.write(f"not found: {cmd[0]} (JDK 11+ needed; set --jdeps/--javap or JAVA_HOME)\n")
        raise SystemExit(2)
    return result


def tool(name, explicit):
    if explicit:
        return explicit
    home = os.environ.get("JAVA_HOME")
    if home and os.path.exists(os.path.join(home, "bin", name)):
        return os.path.join(home, "bin", name)
    return shutil.which(name) or name


class Index:
    def __init__(self, args):
        self.args = args
        self.root = os.path.abspath(args.root)
        self.sources = {}       # (package, file name) -> abs path
        self.all_sources = []    # test sources (not src/main) for the "no class" report
        self.class_file = {}    # fqcn -> abs .class path
        self.class_source = {}  # fqcn -> abs source path
        self.deps = {}          # fqcn -> set of fqcn it depends on

    def rel(self, path):
        return os.path.relpath(path, self.root).replace(os.sep, "/")

    # ------------------------------------------------------------ sources
    def index_sources(self):
        for path in walk_files(self.root, ".java"):
            try:
                with open(path, encoding="utf-8", errors="replace") as handle:
                    head = handle.read(20000)
            except OSError:
                continue
            match = PACKAGE.search(head)
            package = match.group(1) if match else ""
            self.sources.setdefault((package, os.path.basename(path)), path)
            norm = path.replace(os.sep, "/")
            if "/src/main/" not in norm or self.args.include_main:
                self.all_sources.append(path)

    # ------------------------------------------------------------ classes
    def index_classes(self, class_dirs):
        for base in class_dirs:
            for path in walk_files_all(base, ".class"):
                rel = os.path.relpath(path, base)[:-len(".class")]
                if rel.endswith("module-info") or rel.endswith("package-info"):
                    continue
                fqcn = rel.replace(os.sep, ".")
                self.class_file[fqcn] = path

    def source_names(self):
        """SourceFile attribute for every class, from one javap call per batch."""
        names = {}
        javap = tool("javap", self.args.javap)
        classes = sorted(self.class_file)
        for start in range(0, len(classes), 200):
            batch = classes[start:start + 200]
            result = run([javap, "-v", "-p", "-c", *[self.class_file[c] for c in batch]])
            if result.returncode != 0 and not result.stdout:
                sys.stderr.write(result.stderr)
                raise SystemExit(2)
            self.parse_javap(result.stdout, names)
        return names

    def parse_javap(self, text, names):
        current = None
        for line in text.splitlines():
            if line.startswith("Classfile "):
                path = line[len("Classfile "):].strip()
                current = self.fqcn_of.get(os.path.abspath(path))
                self.javap_text.setdefault(current, [])
            if current is None:
                continue
            self.javap_text[current].append(line)
            if line.startswith('SourceFile: "'):
                names[current] = line.split('"')[1]

    def map_sources(self, names):
        for fqcn in self.class_file:
            package, _, simple = fqcn.rpartition(".")
            source_name = names.get(fqcn) or simple.split("$")[0] + ".java"
            path = self.sources.get((package, source_name))
            if path:
                self.class_source[fqcn] = path

    def jdeps(self, class_dirs):
        jdeps = tool("jdeps", self.args.jdeps)
        for base in class_dirs:
            result = run([jdeps, "-verbose:class", "-filter:none", base])
            if result.returncode != 0:
                sys.stderr.write(result.stderr or result.stdout)
                sys.stderr.write(f"jdeps failed on {base}\n")
                raise SystemExit(2)
            for line in result.stdout.splitlines():
                match = JDEPS_LINE.match(line)
                if match:
                    self.deps.setdefault(match.group(1), set()).add(match.group(2))

    # ------------------------------------------------------------ helpers
    def find_helpers(self, target_classes):
        methods = []  # (fqcn, name, descriptor, info)
        for fqcn in sorted(self.javap_text):
            if fqcn is None:
                continue
            methods.extend(parse_methods(fqcn, self.javap_text[fqcn]))
        found = {}
        for m in methods:
            why = direct_assertion(m)
            if why:
                found[(m["owner"], m["name"], m["descriptor"])] = why
        changed = True
        while changed:
            changed = False
            names = {(n, d) for (_, n, d) in found}
            for m in methods:
                key = (m["owner"], m["name"], m["descriptor"])
                if key in found or not m["eligible"] or not m["loads_param"]:
                    continue
                for owner, name, desc in m["invokes"]:
                    if (owner.replace("/", "."), name, desc) in found or (name, desc) in names:
                        found[key] = "calls-helper"
                        changed = True
                        break
        helpers = []
        for (owner, name, desc), why in found.items():
            outer = owner.split("$")[0]
            source = self.class_source.get(owner) or self.class_source.get(outer)
            if not source or owner not in target_classes:
                continue
            helpers.append({"name": name, "qualified": f"{owner}#{name}{desc}",
                            "file": self.rel(source), "reason": why})
        helpers.sort(key=lambda h: (h["file"], h["name"]))
        return helpers


def walk_files_all(root, suffix):
    for current, _, files in os.walk(root):
        for name in files:
            if name.endswith(suffix):
                yield os.path.join(current, name)


def param_slots(descriptor, is_static):
    """(local slots that hold parameters, parameter type names like io/restassured/response/Response)."""
    slots, types = set(), []
    slot = 0 if is_static else 1
    i = 0
    while i < len(descriptor):
        dims = 0
        while descriptor[i] == "[":
            dims += 1
            i += 1
        if descriptor[i] == "L":
            end = descriptor.index(";", i)
            name = descriptor[i + 1:end]
            i = end + 1
        else:
            name = descriptor[i]
            i += 1
        types.append("[" * dims + name)
        slots.add(slot)
        slot += 2 if dims == 0 and name in ("J", "D") else 1
    return slots, types


def parse_methods(fqcn, lines):
    out = []
    current = None
    in_annotations = False
    for line in lines:
        if line.startswith("  ") and not line.startswith("   ") and line.rstrip().endswith(";") and "(" in line:
            head = line.strip()
            name = head.split("(")[0].split()[-1]
            current = {"owner": fqcn, "name": name.split(".")[-1], "descriptor": "", "static": " static " in f" {head} ",
                       "annotations": set(), "invokes": [], "loads": set(), "flags": ""}
            out.append(current)
            in_annotations = False
            continue
        if current is None:
            continue
        match = DESCRIPTOR.match(line)
        if match and not current["descriptor"]:
            current["descriptor"] = f"({match.group(1)}){match.group(2)}"
            current["params_desc"] = match.group(1)
            continue
        match = FLAGS.match(line)
        if match and not current["flags"]:
            current["flags"] = match.group(1)
            continue
        if line.strip() in ("RuntimeVisibleAnnotations:", "RuntimeInvisibleAnnotations:"):
            in_annotations = True
            continue
        if in_annotations:
            stripped = line.strip()
            if re.match(r"^\d+: #\d+", stripped):
                continue
            match = ANNOTATION_TYPE.match(line)
            if match and "." in match.group(1) and not stripped.endswith(":"):
                current["annotations"].add(match.group(1).rsplit(".", 1)[-1])
                continue
            in_annotations = False
        match = INVOKE.search(line)
        if match:
            owner = match.group(1) or fqcn.replace(".", "/")
            current["invokes"].append((owner, match.group(2), match.group(3)))
        for match in LOAD.finditer(line):
            current["loads"].add(int(match.group(1) or match.group(2)))
    for m in out:
        slots, types = param_slots(m.get("params_desc", ""), m["static"])
        m["param_types"] = types
        m["loads_param"] = bool(slots & m["loads"])
        simple = fqcn.rsplit(".", 1)[-1].rsplit("$", 1)[-1]
        m["eligible"] = (bool(types) and m["name"] not in ("<init>", "<clinit>", simple)
                         and not m["name"].startswith("lambda$") and "ACC_SYNTHETIC" not in m["flags"]
                         and "ACC_BRIDGE" not in m["flags"]
                         and not (m["annotations"] & TEST_ANNOTATIONS))
    return out


def direct_assertion(m):
    if not m["eligible"] or not m["loads_param"]:
        return None
    response_param = any(t in RESPONSE_TYPES for t in m["param_types"])
    for owner, name, _ in m["invokes"]:
        if owner.startswith(ASSERT_OWNERS) and (name.startswith("assert") or name == "that"):
            return "assert"
        if response_param and owner.startswith("io/restassured/") and name in RESPONSE_CHECKS:
            return "response"
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--root", default=".", help="repository root (default .)")
    parser.add_argument("--classes", action="append", default=[],
                        help="compiled test class folder (repeatable; default: found under --root)")
    parser.add_argument("--out", required=True, help="output folder")
    parser.add_argument("--include-indirect", action="store_true",
                        help="also list files whose classes only use a target class")
    parser.add_argument("--include-main", action="store_true", help="also read production classes")
    parser.add_argument("--no-helpers", action="store_true", help="skip assertion helper detection")
    parser.add_argument("--jdeps", help="jdeps binary (default: JAVA_HOME/bin or PATH)")
    parser.add_argument("--javap", help="javap binary (default: JAVA_HOME/bin or PATH)")
    parser.add_argument("--quiet", action="store_true")
    args = parser.parse_args()

    root = os.path.abspath(args.root)
    class_dirs = [os.path.abspath(os.path.join(root, c)) if not os.path.isabs(c) else c for c in args.classes]
    class_dirs = class_dirs or find_class_dirs(root, args.include_main)
    class_dirs = [d for d in class_dirs if os.path.isdir(d) and any(walk_files_all(d, ".class"))]
    if not class_dirs:
        sys.stderr.write(
            "ra-jdeps-index: 컴파일된 테스트 클래스가 없습니다 "
            "(target/test-classes 또는 build/classes/java/test).\n"
            "  먼저 빌드하세요: mvn -q -DskipTests test-compile  또는  ./gradlew testClasses\n"
            "  빌드가 안 되는 저장소는 restassured-index-source를 쓰세요.\n")
        return 2

    index = Index(args)
    index.index_sources()
    index.index_classes(class_dirs)
    index.fqcn_of = {os.path.abspath(p): c for c, p in index.class_file.items()}
    index.javap_text = {}
    index.map_sources(index.source_names())
    index.jdeps(class_dirs)

    in_repo = set(index.class_file)
    direct = {c for c in in_repo if any(d.startswith(RA_PREFIX) for d in index.deps.get(c, ()))}
    indirect = set()
    grew = True
    while grew:
        grew = False
        for c in in_repo - direct - indirect:
            if index.deps.get(c, set()) & (direct | indirect):
                indirect.add(c)
                grew = True

    def files_of(classes):
        out = {}
        for c in classes:
            src = index.class_source.get(c)
            if src:
                out.setdefault(index.rel(src), set()).add(c)
        return out

    direct_files = files_of(direct)
    indirect_files = {f: cs for f, cs in files_of(indirect).items() if f not in direct_files}
    listed = sorted(direct_files) + (sorted(indirect_files) if args.include_indirect else [])

    mapped = {index.rel(s) for s in index.class_source.values()}
    without_classes = sorted(index.rel(s) for s in index.all_sources if index.rel(s) not in mapped)
    without_source = sorted(c for c in in_repo if c not in index.class_source and "$" not in c)
    stale = []
    for path in sorted(mapped):
        abs_src = os.path.join(root, path)
        newest = max((os.path.getmtime(index.class_file[c]) for c, s in index.class_source.items()
                      if index.rel(s) == path), default=0)
        if os.path.getmtime(abs_src) > newest + 1:
            stale.append(path)

    target_classes = direct | (indirect if args.include_indirect else set())
    target_classes |= {c for c in in_repo if c.split("$")[0] in target_classes}
    helpers = [] if args.no_helpers else index.find_helpers(target_classes)

    os.makedirs(args.out, exist_ok=True)
    with open(os.path.join(args.out, "targets.txt"), "w", encoding="utf-8") as handle:
        handle.writelines(f"{f}\n" for f in listed)
    with open(os.path.join(args.out, "helpers.txt"), "w", encoding="utf-8") as handle:
        handle.writelines(f"{n}\n" for n in sorted({h["name"] for h in helpers}))
    data = {
        "tool": "restassured-index-jdeps",
        "version": VERSION,
        "class_dirs": [index.rel(d) for d in class_dirs],
        "classes_read": len(in_repo),
        "targets": [{"file": f, "reason": "bytecode", "classes": sorted(direct_files[f])}
                    for f in sorted(direct_files)],
        "indirect": [{"file": f, "reason": "uses-target-class", "classes": sorted(indirect_files[f])}
                     for f in sorted(indirect_files)],
        "helpers": helpers,
        "sources_without_classes": without_classes,
        "classes_without_source": without_source,
        "stale_sources": stale,
    }
    with open(os.path.join(args.out, "index.json"), "w", encoding="utf-8") as handle:
        json.dump(data, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
    if not args.quiet:
        sys.stderr.write(
            f"ra-jdeps-index: {len(in_repo)} classes read, {len(direct_files)} targets, "
            f"{len(indirect_files)} indirect ({'included' if args.include_indirect else 'not included'}), "
            f"{len(helpers)} helpers, {len(without_classes)} sources without classes"
            f"{', ' + str(len(stale)) + ' stale sources' if stale else ''}\n")
        if without_classes:
            sys.stderr.write("  sources without classes (not checked by this tool; try restassured-index-source):\n")
            for f in without_classes[:10]:
                sys.stderr.write(f"    {f}\n")
            if len(without_classes) > 10:
                sys.stderr.write(f"    ... {len(without_classes) - 10} more in index.json\n")
        if stale:
            sys.stderr.write("  sources newer than their classes (rebuild first): " + ", ".join(stale[:5]) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
