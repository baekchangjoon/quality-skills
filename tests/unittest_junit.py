#!/usr/bin/env python3
"""Run unittest as usual and also write the results as JUnit XML (standard library only).

Usage: python3 tests/unittest_junit.py OUT.xml discover -s tests -p 'test_*.py' -v
       python3 tests/unittest_junit.py OUT.xml tests/loadtest_cases.py -v
"""
import collections
import importlib.util
import pathlib
import re
import sys
import time
import unittest
import xml.etree.ElementTree as ElementTree

NOT_XML = re.compile("[^\t\n\r\u0020-\ud7ff\ue000-\ufffd\U00010000-\U0010ffff]")


class JUnitResult(unittest.TextTestResult):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.cases = []
        self.started = 0.0

    def startTest(self, test):
        self.started = time.monotonic()
        self.outcomes = []
        super().startTest(test)

    def stopTest(self, test):
        self.record(test, time.monotonic() - self.started, self.outcomes)
        super().stopTest(test)

    def record(self, test, seconds, outcomes):
        class_name, _, method = test.id().rpartition(".")
        self.cases.append((class_name, method, seconds, outcomes))

    def note(self, test, tag, text):
        # setUpClass and import errors arrive without startTest and carry an _ErrorHolder
        if isinstance(test, unittest.TestCase):
            self.outcomes.append((tag, text))
        else:
            self.cases.append(("unittest", str(test), 0.0, [(tag, text)]))

    def addError(self, test, err):
        super().addError(test, err)
        self.note(test, "error", self.errors[-1][1])

    def addFailure(self, test, err):
        super().addFailure(test, err)
        self.note(test, "failure", self.failures[-1][1])

    def addSkip(self, test, reason):
        super().addSkip(test, reason)
        self.note(test, "skipped", reason)

    def addUnexpectedSuccess(self, test):
        super().addUnexpectedSuccess(test)
        self.note(test, "failure", "unexpected success")

    def addSubTest(self, test, subtest, err):
        super().addSubTest(test, subtest, err)
        if err is not None:
            tag, found = ("failure", self.failures) if issubclass(err[0], test.failureException) else ("error", self.errors)
            self.outcomes.append((tag, f"{subtest}\n{found[-1][1]}"))


def write_xml(path, cases):
    root = ElementTree.Element("testsuites")
    by_class = collections.defaultdict(list)
    for case in cases:
        by_class[case[0]].append(case)
    for class_name, rows in by_class.items():
        tags = [next((tag for tag, _ in outcomes if tag != "skipped"), outcomes[0][0] if outcomes else "") for *_, outcomes in rows]
        suite = ElementTree.SubElement(
            root, "testsuite", name=class_name, tests=str(len(rows)), failures=str(tags.count("failure")),
            errors=str(tags.count("error")), skipped=str(tags.count("skipped")), time=f"{sum(row[2] for row in rows):.3f}")
        for (_, method, seconds, outcomes), tag in zip(rows, tags):
            case = ElementTree.SubElement(suite, "testcase", classname=class_name, name=method, time=f"{seconds:.3f}")
            if tag:
                text = NOT_XML.sub("?", "\n".join(detail for kind, detail in outcomes if kind == tag))
                ElementTree.SubElement(case, tag, message=(text.strip().splitlines() or [""])[-1]).text = text
    pathlib.Path(path).parent.mkdir(parents=True, exist_ok=True)
    ElementTree.ElementTree(root).write(path, encoding="utf-8", xml_declaration=True)


def main():
    out, *args = sys.argv[1:]
    module = None
    if args and args[0].endswith(".py"):
        source = pathlib.Path(args.pop(0)).resolve()
        sys.path.insert(0, str(source.parent))
        spec = importlib.util.spec_from_file_location(source.stem, source)
        module = importlib.util.module_from_spec(spec)
        sys.modules[source.stem] = module
        spec.loader.exec_module(module)
    results = []

    class Runner(unittest.TextTestRunner):
        resultclass = JUnitResult

        def run(self, test):
            result = super().run(test)
            results.extend(result.cases)
            return result

    program = unittest.main(module=module, argv=["unittest", *args], testRunner=Runner, exit=False)
    write_xml(out, results)
    result = program.result
    if not result.wasSuccessful():
        sys.exit(1)
    sys.exit(5 if not result.testsRun and not result.skipped else 0)  # 5: no tests ran, as in unittest since Python 3.12


if __name__ == "__main__":
    main()
