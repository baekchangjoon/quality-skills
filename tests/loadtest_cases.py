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
SCRIPT_NAME = {"k6": "{name}.js", "locust": "locustfile.py", "jmeter": "{name}.jmx"}
BARE = {"test_name": "bare-flow", "base_url": "https://api.example.com"}


def skill_dir(engine):
    return os.path.join(REPO_ROOT, "skills", engine + "-load-test")


def example_config(engine):
    with open(os.path.join(skill_dir(engine), "assets", "example-config.json"), encoding="utf-8") as handle:
        config = json.load(handle)
    config["generated_at"] = "2026-01-01 00:00:00"  # fixed, so two runs of one config give the same script
    return config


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

    def __init__(self, engine, config, env, validate=False):
        self.work = tempfile.mkdtemp(prefix="loadtest-selftest-")
        config_path = os.path.join(self.work, "config.json")
        with open(config_path, "w", encoding="utf-8") as handle:
            json.dump(config, handle)  # ASCII with escapes, so any string can be written
        self.out = os.path.join(self.work, "out")
        generator = os.path.join(skill_dir(engine), "scripts", "generate_" + engine + ".py")
        # --no-validate: without it the generator starts Taurus, if installed, against base_url.
        command = [sys.executable, generator, "--config", config_path, "--output", self.out]
        if not validate:
            command.append("--no-validate")
        # cwd is the temporary directory: the generator must find its template from any directory.
        self.run = subprocess.run(command, cwd=self.work, env=env, capture_output=True, text=True, timeout=180)
        name = config.get("test_name", "missing") if isinstance(config, dict) else "missing"
        name = name if isinstance(name, str) else "missing"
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
    #: the login password as the script must read it: a reference to the environment, never a value
    password_reference = None
    #: other mentions of the variable's name that carry no value (k6: the hint in the login failure message)
    password_mentions_elsewhere = 0

    @classmethod
    def setUpClass(cls):
        if cls.engine is None:
            raise unittest.SkipTest("base class")
        # A stand-in bzt is first on PATH for every run of this class, so no case can start a real
        # Taurus (which would send requests to base_url) even if --no-validate stopped working.
        cls.fake_dir = tempfile.mkdtemp(prefix="loadtest-fake-bzt-")
        cls.bzt_log = os.path.join(cls.fake_dir, "calls.log")
        fake = os.path.join(cls.fake_dir, "bzt")
        with open(fake, "w", encoding="utf-8") as handle:
            handle.write('#!/bin/sh\necho "$@" >> "$FAKE_BZT_LOG"\n')
        os.chmod(fake, 0o755)
        cls.env = dict(os.environ, PATH=cls.fake_dir + os.pathsep + os.environ.get("PATH", ""), FAKE_BZT_LOG=cls.bzt_log)
        cls.runs = {
            "example": Generated(cls.engine, example_config(cls.engine), cls.env),
            "minimal": Generated(cls.engine, minimal_config(cls.engine), cls.env),
        }

    @classmethod
    def tearDownClass(cls):
        for run in cls.runs.values():
            run.cleanup()
        shutil.rmtree(cls.fake_dir, ignore_errors=True)

    def generate(self, config, validate=False):
        run = Generated(self.engine, config, self.env, validate=validate)
        self.addCleanup(run.cleanup)
        return run

    def assert_generated(self, run):
        self.assertEqual(run.run.returncode, 0, run.run.stdout[-1500:] + run.run.stderr[-1500:])
        self.assertTrue(run.script, "no script at " + run.script_path)
        self.assertTrue(os.path.isfile(run.zip_path), "no package at " + run.zip_path)

    def check_bare(self, script):
        raise NotImplementedError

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

    def test_password_is_read_from_the_environment_with_no_fallback_value(self):
        script = self.runs["example"].script
        self.assertTrue(script)
        self.assertIn(self.password_reference, script)
        self.assertEqual(script.count("AUTH_PASSWORD"), 1 + self.password_mentions_elsewhere)

    def test_config_with_only_name_and_url_gets_the_interactive_defaults(self):
        """SKILL.md sends the agent to --config. Keys it leaves out get what the questions default to."""
        run = self.generate(dict(BARE))
        self.assert_generated(run)
        self.check_bare(run.script)

    def test_config_without_a_required_key_stops_with_a_message(self):
        for missing in ("test_name", "base_url"):
            config = dict(BARE)
            del config[missing]
            run = self.generate(config)
            self.assertEqual(run.run.returncode, 2, run.run.stdout[-800:] + run.run.stderr[-800:])
            self.assertIn(missing, run.run.stderr)
            self.assertNotIn("Traceback", run.run.stderr)
            self.assertFalse(os.path.exists(os.path.join(run.out, "bare-flow")), "wrote a script for an unusable config")

    def test_enabled_feature_without_its_own_required_key_stops_with_a_message(self):
        """Switching a feature on makes its keys required: no script with an empty login path or CSV name."""
        cases = [
            ({"auth_type": "jwt"}, "auth_endpoint"),
            ({"auth_type": "oauth2"}, "token_url"),
            ({"auth_type": "kerberos"}, "auth_type"),
            ({"use_test_data": True}, "csv_columns"),
            ({"business_flow": [{"name": "no path", "method": "GET"}]}, "business_flow[1].endpoint"),
            ({"cleanup_enabled": True, "cleanup_steps": [{"name": "no path"}]}, "cleanup_steps[1].endpoint"),
        ]
        for extra, named in cases:
            with self.subTest(extra=extra):
                run = self.generate(dict(BARE, **extra))
                self.assertEqual(run.run.returncode, 2, run.run.stdout[-800:] + run.run.stderr[-800:])
                self.assertIn(named, run.run.stderr)
                self.assertNotIn("Traceback", run.run.stderr)
                self.assertFalse(os.path.exists(os.path.join(run.out, "bare-flow")))

    def test_enabled_feature_gets_the_interactive_defaults_for_its_other_keys(self):
        jwt = self.generate(dict(BARE, auth_type="jwt", auth_endpoint="/login"))
        self.assert_generated(jwt)
        self.assertIn("Bearer", jwt.script)
        self.assertIn(self.default_token_path, jwt.script)

        api_key = self.generate(dict(BARE, auth_type="api_key"))
        self.assert_generated(api_key)
        self.assertIn("X-API-Key", api_key.script)

        oauth2 = self.generate(dict(BARE, auth_type="oauth2", token_url="https://auth.example.com/oauth/token"))
        self.assert_generated(oauth2)
        self.assertIn("OAUTH_CLIENT_ID", oauth2.script)
        self.assertIn("OAUTH_CLIENT_SECRET", oauth2.script)

        data = self.generate(dict(BARE, use_test_data=True, csv_columns="username,password"))
        self.assert_generated(data)
        with zipfile.ZipFile(data.zip_path) as package:
            self.assertIn("data/test_data.csv", package.namelist())
        self.assertIn("test_data.csv", data.script)

    #: how the script reads a token at the default path
    default_token_path = None
    #: config changes this engine must refuse, each with a word its message must contain
    refused_values = ()
    #: a top-level key this engine writes into the script as a bare number
    number_key = None
    #: text that would end a string in this engine's script
    unsafe_text = None

    def test_values_that_would_break_out_of_the_script_are_refused(self):
        """Config values go into the script as text. Ones that could end a string, start code or leave the folder stop the run."""
        step = {"name": "one", "method": "GET", "endpoint": "/x"}
        cases = [
            ({"business_flow": [dict(step, method="TRACE")]}, "method"),
            ({"test_name": "../escape"}, "test_name"),
            ({"test_name": "a/b"}, "test_name"),
            ({"use_test_data": True, "csv_columns": "a,b", "test_data_file": "../../escape.csv"}, "test_data_file"),
            ({"business_flow": [dict(step, name="two\nlines")]}, "business_flow[1].name"),
            ({"auth_type": "oauth2", "token_url": "https://auth.example.com/t", "client_id_env": "A;evil()"}, "client_id_env"),
            ({"business_flow": [dict(step, expected_status="200 || true")]}, "business_flow[1].expected_status"),
            ({"business_flow": [dict(step, name="two\u2028lines")]}, "business_flow[1].name"),
            # a header that happens to be called body is still a header, not a request body
            ({"common_headers": {"body": self.unsafe_text}}, "common_headers.body"),
            ({self.number_key: "1 }], x: [{ (a) ; b"}, self.number_key),
            ({self.number_key: True}, self.number_key),
        ] + list(self.refused_values)
        for extra, named in cases:
            with self.subTest(extra=extra):
                run = self.generate(dict(BARE, **extra))
                self.assertEqual(run.run.returncode, 2, run.run.stdout[-800:] + run.run.stderr[-800:])
                self.assertIn(named, run.run.stderr)
                self.assertNotIn("Traceback", run.run.stderr)
                self.assertFalse(os.path.exists(os.path.join(run.out, extra.get("test_name", "bare-flow"))))
                # nothing was written next to the config or inside the (possibly created, empty) output folder
                self.assertLessEqual(set(os.listdir(run.work)), {"config.json", "out"})
                self.assertEqual(os.listdir(run.out) if os.path.isdir(run.out) else [], [])

    def test_object_or_list_where_one_value_belongs_is_refused(self):
        """A list or object is pasted in as Python text, with quotes of its own: ['+evil()+'] would run in a k6 script."""
        step = {"name": "one", "method": "GET", "endpoint": "/x"}
        cases = [
            ({"base_url": ["+evil()+"]}, "base_url"),
            ({"test_name": ["bare-flow"]}, "test_name"),
            ({"auth_type": "jwt", "auth_endpoint": {"x": "); evil(); ("}}, "auth_endpoint"),
            ({"common_headers": {"X-A": ["+evil()+"]}}, "common_headers.X-A"),
            ({"common_query_params": {"q": {"a": "b"}}}, "common_query_params.q"),
            ({"common_headers": ["X-A: 1"]}, "common_headers"),
            ({"business_flow": {"name": "one"}}, "business_flow"),
            ({"business_flow": ["GET /x"]}, "business_flow[1]"),
            ({"business_flow": [dict(step, name=["+evil()+"])]}, "business_flow[1].name"),
            ({"business_flow": [dict(step, endpoint=["/x"])]}, "business_flow[1].endpoint"),
            ({"business_flow": [dict(step, extract="id")]}, "business_flow[1].extract"),
            ({"business_flow": [dict(step, extract={"var": ["id"], "path": "id"})]}, "business_flow[1].extract"),
            ({"business_flow": [dict(step, extract={"var": "id", "path": ["+evil()+"]})]}, "business_flow[1].extract"),
            # wrong types that used to end in a traceback instead of a message
            ({"test_name": True}, "test_name"),
            ({"base_url": 5}, "base_url"),
            ({"use_test_data": True, "csv_columns": 5}, "csv_columns"),
            ({"business_flow": [dict(step, name=None)]}, "business_flow[1].name"),
            ({"business_flow": [dict(step, name=7)]}, "business_flow[1].name"),
            ({"business_flow": [dict(step, endpoint=7)]}, "business_flow[1].endpoint"),
            ({self.number_key: 10 ** 400}, self.number_key),
            ({"business_flow": [dict(step, name="lone \ud800 surrogate")]}, "business_flow[1].name"),
            ({"cleanup_enabled": True, "cleanup_steps": [dict(step, endpoint={"a": "b"})]}, "cleanup_steps[1].endpoint"),
        ]
        for extra, named in cases:
            with self.subTest(extra=extra):
                run = self.generate(dict(BARE, **extra))
                self.assertEqual(run.run.returncode, 2, run.run.stdout[-800:] + run.run.stderr[-800:])
                self.assertIn(named, run.run.stderr)
                self.assertNotIn("Traceback", run.run.stderr)
                self.assertEqual(os.listdir(run.out) if os.path.isdir(run.out) else [], [])

    def test_null_where_an_object_or_list_belongs_means_empty(self):
        """null is what a config writer puts for "none": same result as leaving the key out."""
        bare = self.generate(dict(BARE, generated_at="2026-01-01 00:00:00"))
        self.assert_generated(bare)
        nulls = dict(BARE, generated_at="2026-01-01 00:00:00", common_headers=None, common_query_params=None,
                     business_flow=None, cleanup_steps=None)
        run = self.generate(nulls)
        self.assert_generated(run)
        self.assertEqual(run.script, bare.script)

        cleanup = self.generate(dict(nulls, cleanup_enabled=True))
        self.assert_generated(cleanup)
        self.assertNotIn("Traceback", cleanup.run.stderr)

        step = {"name": "API 호출", "method": "GET", "endpoint": "/", "extract": None}
        no_extract = self.generate(dict(BARE, generated_at="2026-01-01 00:00:00", business_flow=[step]))
        self.assert_generated(no_extract)
        self.assertEqual(no_extract.script, bare.script)

    def test_config_that_is_not_an_object_is_refused(self):
        run = self.generate(["not", "a", "config"])
        self.assertEqual(run.run.returncode, 2, run.run.stdout[-800:] + run.run.stderr[-800:])
        self.assertNotIn("Traceback", run.run.stderr)

    def test_lowercase_method_gives_the_same_script(self):
        """'post' used to pass as a method but lose its request body."""
        config = example_config(self.engine)
        for step in config["business_flow"] + config["cleanup_steps"]:
            step["method"] = step["method"].lower()
        run = self.generate(config)
        self.assert_generated(run)
        self.assertEqual(run.script, self.runs["example"].script)

    def test_taurus_check_runs_by_default_and_not_with_no_validate(self):
        """The stand-in bzt records its arguments: never called with --no-validate, once without."""
        skipped = self.generate(minimal_config(self.engine))
        self.assert_generated(skipped)
        self.assertFalse(os.path.exists(self.bzt_log), "bzt was started despite --no-validate")

        checked = self.generate(minimal_config(self.engine), validate=True)
        self.assert_generated(checked)
        with open(self.bzt_log, encoding="utf-8") as handle:
            calls = handle.read().splitlines()
        os.remove(self.bzt_log)
        self.assertEqual(len(calls), 1, calls)
        self.assertIn(os.path.basename(checked.script_path), calls[0])


class K6Case(GeneratorCase):
    engine = "k6"
    number_key = "peak_users"
    unsafe_text = "a'b"
    refused_values = (
        ({"business_flow": [dict({"name": "one", "method": "GET", "endpoint": "/x"}, name="customer's order")]}, "business_flow[1].name"),
        ({"cleanup_enabled": True, "cleanup_description": "${evil()}", "cleanup_steps": []}, "cleanup_description"),
        ({"common_headers": {"X-A": "a\\"}}, "common_headers.X-A"),
    )
    default_token_path = "res.json('token')"
    password_reference = "password: __ENV.AUTH_PASSWORD,"
    password_mentions_elsewhere = 1

    def check_bare(self, script):
        self.assertIn("{ duration: '30s',      target: 100 },", script)
        self.assertIn("'http_req_duration':       ['p(95)<2000'],", script)
        self.assertIn("const COMMON_HEADERS = {};", script)
        self.assertEqual(re.findall(r"http\.request\(\s*'(\w+)',\s*buildUrl\('([^']+)'\)", script), [("GET", "/")])
        self.assertNotIn("export function teardown", script)

    def test_script_parses_as_javascript_module(self):
        node = shutil.which("node")
        if not node:
            self.skipTest("node not found")
        for run in list(self.runs.values()) + [self.generate(dict(BARE))]:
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
    number_key = "wait_min"
    unsafe_text = 'a"b'
    refused_values = (
        ({"business_flow": [dict({"name": "one", "method": "GET", "endpoint": "/x"}, name="x(self=print(1)):#")]}, "business_flow[1].name"),
        ({"cleanup_enabled": True, "cleanup_steps": [{"name": "c", "endpoint": "/a{__import__('os')}"}]}, "cleanup_steps[1].endpoint"),
        ({"common_headers": {"X-A": 'a"b'}}, "common_headers.X-A"),
        ({"class_name": "X(object)"}, "class_name"),
    )
    default_token_path = 'keys = "token".split(".")'
    password_reference = '"password": os.environ.get("AUTH_PASSWORD", ""),'

    def check_bare(self, script):
        compile(script, "locustfile.py", "exec")
        self.assertIn("wait_time = between(1, 3)", script)
        self.assertEqual(len(re.findall(r"^    @task$", script, re.MULTILINE)), 1)
        self.assertIn('_build_url("/")', script)
        self.assertIn("class BareFlowUser(HttpUser)", script)
        self.assertNotIn("def on_test_stop", script)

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

    def test_every_step_sends_the_token(self):
        script = self.runs["example"].script
        self.assertTrue(script)
        self.assertIn('self._auth_headers = _build_headers({"Authorization": "Bearer " + token})', script)
        calls = re.findall(r"with self\.client\.(\w+)\((.*?)\) as resp:", script, re.DOTALL)
        self.assertEqual([method for method, _ in calls], ["get", "post", "delete"])
        for method, arguments in calls:
            self.assertIn("headers=self._auth_headers,", arguments, method)


class JMeterCase(GeneratorCase):
    engine = "jmeter"
    number_key = "num_threads"
    unsafe_text = "a<b"
    refused_values = (
        ({"business_flow": [dict({"name": "one", "method": "GET", "endpoint": "/x"}, endpoint="/x?a=${__groovy(1)}")]}, "business_flow[1].endpoint"),
        ({"business_flow": [dict({"name": "one", "method": "GET", "endpoint": "/x"}, method="POST", body='{"at": "${__time()}"}')]}, "business_flow[1].body"),
        ({"business_flow": [dict({"name": "one", "method": "GET", "endpoint": "/x"}, name="a<b")]}, "business_flow[1].name"),
        ({"common_headers": {"X-A": "a&b"}}, "common_headers.X-A"),
    )

    def test_variable_reference_and_object_body_are_kept(self):
        """${name} is how a JMeter step uses a value an earlier step extracted. An object body is written as JSON."""
        flow = [{"name": "read", "method": "PUT", "endpoint": "/orders/${orderId}", "body": {"gift": True, "note": None}}]
        run = self.generate(dict(BARE, business_flow=flow))
        self.assert_generated(run)
        _, props = self.samplers(run.script)
        self.assertEqual(props["read"]["HTTPSampler.path"], "/orders/${orderId}")
        self.assertEqual(json.loads(props["read"]["Argument.value"]), {"gift": True, "note": None})
    default_token_path = '<stringProp name="JSONPathExtractor.jsonPathExprs">$.token</stringProp>'
    password_reference = '"password":"${__P(AUTH_PASSWORD,)}"'

    @staticmethod
    def samplers(script):
        plan = xml.dom.minidom.parseString(script.encode("utf-8"))
        props = {}
        for sampler in plan.getElementsByTagName("HTTPSamplerProxy"):
            props[sampler.getAttribute("testname")] = {
                node.getAttribute("name"): "".join(child.data for child in node.childNodes if child.nodeType == child.TEXT_NODE)
                for node in sampler.getElementsByTagName("stringProp")
            }
        return plan, props

    def check_bare(self, script):
        plan, props = self.samplers(script)
        self.assertEqual(len(props), 1)
        (sampler,) = props.values()
        self.assertEqual((sampler["HTTPSampler.method"], sampler["HTTPSampler.path"]), ("GET", "/"))
        integers = {node.getAttribute("name"): node.firstChild.data for node in plan.getElementsByTagName("integerProp")}
        self.assertEqual(integers["ThreadGroup.num_threads"], "100")
        self.assertEqual(integers["ThreadGroup.ramp_time"], "30")
        self.assertIn('<stringProp name="ConstantTimer.delay">1000</stringProp>', script)
        self.assertIn('<stringProp name="HTTPSampler.domain">api.example.com</stringProp>', script)

    def test_plan_is_well_formed_xml(self):
        for run in self.runs.values():
            self.assert_generated(run)
            xml.dom.minidom.parseString(run.script.encode("utf-8"))

    def test_samplers_and_query_params(self):
        run = self.runs["example"]
        self.assert_generated(run)
        _, props = self.samplers(run.script)
        self.assertEqual(props["list products"]["HTTPSampler.path"], "/api/products?locale=ko&version=v1")
        self.assertEqual(props["list products"]["HTTPSampler.method"], "GET")
        self.assertEqual(props["create order"]["HTTPSampler.method"], "POST")
        self.assertEqual(json.loads(props["create order"]["Argument.value"]), {"sku": "A-1", "quantity": 2})
        self.assertEqual(props["cancel order"]["HTTPSampler.method"], "DELETE")
        self.assertEqual(props["Cleanup - purge test orders"]["HTTPSampler.path"], "/api/test/orders")


def load_tests(loader, tests, pattern):
    del tests, pattern  # the abstract GeneratorCase must not be collected on its own
    suite = unittest.TestSuite()
    for case in (K6Case, LocustCase, JMeterCase):
        suite.addTests(loader.loadTestsFromTestCase(case))
    return suite


if __name__ == "__main__":
    unittest.main()
