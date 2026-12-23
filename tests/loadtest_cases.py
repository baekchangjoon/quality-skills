"""Out-of-process cases for the load-test generators. Run by tests/loadtest-selftest.sh.

Each case runs skills/<engine>-load-test/scripts/generate_<engine>.py --config ... in a
temporary directory and checks what it wrote. No load tool is started and no request is sent.
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
import xml.dom.minidom  # parses only plans this test just generated from its own fixture config
import zipfile

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ENGINES = ("k6", "locust", "jmeter")
SCRIPT_NAME = {"k6": "{name}.js", "locust": "locustfile.py", "jmeter": "{name}.jmx"}


def skill_dir(engine):
    return os.path.join(REPO_ROOT, "skills", engine + "-load-test")


def example_config(engine):
    with open(os.path.join(skill_dir(engine), "assets", "example-config.json"), encoding="utf-8") as handle:
        return json.load(handle)


def minimal_config(engine):
    """The example with every optional part switched off: one GET step, nothing else."""
    config = example_config(engine)
    config["test_name"] = "minimal-flow"
    config["common_headers"] = {}
    config["common_query_params"] = {}
    config["auth_type"] = "none"
    config["use_test_data"] = False
    config["cleanup_enabled"] = False
    config["business_flow"] = config["business_flow"][:1]
    for key in ("cleanup_steps", "cleanup_description", "test_data_file", "csv_columns"):
        config.pop(key, None)
    return config


class Generated:
    """One generator run: the files it wrote and what it printed."""

    def __init__(self, engine, config, validate=False, env=None):
        self.engine = engine
        self.work = tempfile.mkdtemp(prefix="loadtest-selftest-")
        config_path = os.path.join(self.work, "config.json")
        with open(config_path, "w", encoding="utf-8") as handle:
            json.dump(config, handle, ensure_ascii=False)
        self.out = os.path.join(self.work, "out")
        generator = os.path.join(skill_dir(engine), "scripts", "generate_" + engine + ".py")
        # cwd is the temporary directory: the generator must find its template from any directory.
        # --no-validate: without it the generator would start Taurus, if installed, against base_url.
        command = [sys.executable, generator, "--config", config_path, "--output", self.out]
        if not validate:
            command.append("--no-validate")
        self.run = subprocess.run(command, cwd=self.work, env=env, capture_output=True, text=True, timeout=180)
        name = config["test_name"]
        self.script_path = os.path.join(self.out, name, SCRIPT_NAME[engine].format(name=name))
        self.zip_path = os.path.join(self.out, name + "_" + engine + ".zip")
        self.script = ""
        if os.path.isfile(self.script_path):
            with open(self.script_path, encoding="utf-8") as handle:
                self.script = handle.read()

    def cleanup(self):
        shutil.rmtree(self.work, ignore_errors=True)


class GeneratorCase(unittest.TestCase):
    engine = None
    runs = {}

    @classmethod
    def setUpClass(cls):
        if cls.engine is None:
            raise unittest.SkipTest("base class")
        cls.runs = {
            "example": Generated(cls.engine, example_config(cls.engine)),
            "minimal": Generated(cls.engine, minimal_config(cls.engine)),
        }

    @classmethod
    def tearDownClass(cls):
        for run in cls.runs.values():
            run.cleanup()

    def assert_generated(self, run):
        self.assertEqual(run.run.returncode, 0, run.run.stdout[-1500:] + run.run.stderr[-1500:])
        self.assertTrue(run.script, "no script at " + run.script_path)
        self.assertTrue(os.path.isfile(run.zip_path), "no package at " + run.zip_path)

    def test_example_config_generates_script_and_package(self):
        run = self.runs["example"]
        self.assert_generated(run)
        with zipfile.ZipFile(run.zip_path) as package:
            names = sorted(package.namelist())
        self.assertEqual(names, sorted(["data/users.csv", os.path.basename(run.script_path)]))

    def test_minimal_config_generates_script_and_package(self):
        run = self.runs["minimal"]
        self.assert_generated(run)
        with zipfile.ZipFile(run.zip_path) as package:
            self.assertEqual(package.namelist(), [os.path.basename(run.script_path)])

    def test_no_credential_value_in_script(self):
        """Credentials are read from the environment (JMeter: properties), never written out."""
        script = self.runs["example"].script
        self.assertTrue(script)
        for name in ("AUTH_USERNAME", "AUTH_PASSWORD"):
            self.assertIn(name, script)
        self.assertNotRegex(script, r"(?i)(password|secret)\s*[:=]\s*['\"][A-Za-z0-9]{6,}['\"]")


    def test_taurus_check_runs_by_default_and_not_with_no_validate(self):
        """A stand-in bzt on PATH records its arguments: called once by default, never with --no-validate."""
        fake_dir = tempfile.mkdtemp(prefix="loadtest-fake-bzt-")
        self.addCleanup(shutil.rmtree, fake_dir, True)
        log = os.path.join(fake_dir, "calls.log")
        fake = os.path.join(fake_dir, "bzt")
        with open(fake, "w", encoding="utf-8") as handle:
            handle.write('#!/bin/sh\necho "$@" >> "$FAKE_BZT_LOG"\n')
        os.chmod(fake, 0o755)
        env = dict(os.environ, PATH=fake_dir + os.pathsep + os.environ.get("PATH", ""), FAKE_BZT_LOG=log)

        skipped = Generated(self.engine, minimal_config(self.engine), validate=False, env=env)
        self.addCleanup(skipped.cleanup)
        self.assert_generated(skipped)
        self.assertFalse(os.path.exists(log), "bzt was started despite --no-validate")

        checked = Generated(self.engine, minimal_config(self.engine), validate=True, env=env)
        self.addCleanup(checked.cleanup)
        self.assert_generated(checked)
        with open(log, encoding="utf-8") as handle:
            calls = handle.read().splitlines()
        self.assertEqual(len(calls), 1, calls)
        self.assertIn(os.path.basename(checked.script_path), calls[0])


class K6Case(GeneratorCase):
    engine = "k6"

    def test_script_parses_as_javascript_module(self):
        node = shutil.which("node")
        if not node:
            self.skipTest("node not found")
        for run in self.runs.values():
            self.assert_generated(run)
            module = os.path.join(run.work, "check.mjs")
            shutil.copyfile(run.script_path, module)
            checked = subprocess.run([node, "--check", module], capture_output=True, text=True, timeout=60)
            self.assertEqual(checked.returncode, 0, checked.stderr[-1500:])

    def test_every_call_uses_a_function_k6_has(self):
        """k6/http has get, post, put, patch, del and request. There is no http.delete."""
        script = self.runs["example"].script
        self.assertTrue(script)
        called = set(re.findall(r"\bhttp\.(\w+)\(", script))
        self.assertTrue(called)
        self.assertLessEqual(called, {"get", "post", "put", "patch", "del", "request"}, called)

    def test_requests_without_body_still_send_headers(self):
        """http.get takes (url, params). A null in the params place drops the headers and the token."""
        script = self.runs["example"].script
        self.assertTrue(script)
        self.assertNotRegex(script, r"http\.get\(\s*[^,]+,\s*null\s*,")
        # every step and teardown call: method, url, body, then the params object that carries the headers
        calls = re.findall(r"http\.request\(\s*'(\w+)',\s*buildUrl\('([^']+)'\),\s*body,\s*\{ headers,", script)
        self.assertEqual(calls, [
            ("GET", "/api/products"), ("POST", "/api/orders"), ("DELETE", "/api/orders/1"), ("DELETE", "/api/test/orders"),
        ])
        self.assertEqual(script.count("http.request("), len(calls))
        self.assertEqual(script.count("const body = null;"), 3)
        self.assertIn('const body = JSON.stringify({"quantity": 2, "sku": "A-1"});', script)

    def test_response_body_is_logged_only_with_debug(self):
        """A failed step logs its status. The body, which can hold personal data, only with DEBUG set, and cut short."""
        script = self.runs["example"].script
        self.assertTrue(script)
        for line in script.splitlines():
            if "res.body" in line:
                self.assertIn("__ENV.DEBUG", line, line)
                self.assertIn(".slice(0, 500)", line, line)
        self.assertEqual(script.count("Unexpected status ${res.status}`"), 3)

    def test_common_query_params(self):
        self.assertIn("const COMMON_PARAMS = 'locale=ko&version=v1';", self.runs["example"].script)
        self.assertIn("const COMMON_PARAMS = '';", self.runs["minimal"].script)


class LocustCase(GeneratorCase):
    engine = "locust"

    def test_script_compiles(self):
        for run in self.runs.values():
            self.assert_generated(run)
            compile(run.script, run.script_path, "exec")

    def test_steps_in_order_and_query_params(self):
        script = self.runs["example"].script
        self.assertTrue(script)
        steps = re.findall(r"def (step_\d+_\w+)\(self\)", script)
        self.assertEqual(steps, ["step_1_list_products", "step_2_create_order", "step_3_cancel_order"])
        self.assertIn('"version": "v1"', script)
        self.assertIn("class ShopOrderFlowUser(HttpUser)", script)


class JMeterCase(GeneratorCase):
    engine = "jmeter"

    def test_plan_is_well_formed_xml(self):
        for run in self.runs.values():
            self.assert_generated(run)
            xml.dom.minidom.parseString(run.script.encode("utf-8"))

    def test_samplers_and_query_params(self):
        run = self.runs["example"]
        self.assert_generated(run)
        plan = xml.dom.minidom.parseString(run.script.encode("utf-8"))
        props = {}
        for sampler in plan.getElementsByTagName("HTTPSamplerProxy"):
            values = {
                node.getAttribute("name"): "".join(child.data for child in node.childNodes if child.nodeType == child.TEXT_NODE)
                for node in sampler.getElementsByTagName("stringProp")
            }
            props[sampler.getAttribute("testname")] = values
        self.assertEqual(props["list products"]["HTTPSampler.path"], "/api/products?locale=ko&version=v1")
        self.assertEqual(props["list products"]["HTTPSampler.method"], "GET")
        self.assertEqual(props["create order"]["HTTPSampler.method"], "POST")
        self.assertEqual(json.loads(props["create order"]["Argument.value"]), {"sku": "A-1", "quantity": 2})
        self.assertEqual(props["cancel order"]["HTTPSampler.method"], "DELETE")
        self.assertEqual(props["Cleanup - purge test orders"]["HTTPSampler.path"], "/api/test/orders")


def load_tests(loader, tests, pattern):
    suite = unittest.TestSuite()
    for case in (K6Case, LocustCase, JMeterCase):
        suite.addTests(loader.loadTestsFromTestCase(case))
    return suite


if __name__ == "__main__":
    unittest.main()
