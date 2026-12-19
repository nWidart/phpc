"""Unit tests for the application baseline harness. They need no PHP, phpc or fixtures."""

import importlib.util
import io
from contextlib import redirect_stderr
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("app_baseline", HERE / "run.py")
baseline = importlib.util.module_from_spec(spec)
spec.loader.exec_module(baseline)

# Prints the pinned Laravel response for the requested URI, or a variation chosen by FAKE.
FAKE = r"""
import os, sys
from pathlib import Path
responses = {args[1]: expected for args, expected in REQUESTS.values()}
mode = os.environ.get("FAKE", "")
body = responses[sys.argv[2]]
if mode == "differ":
    body = body.replace("91", "92")
if mode in ("trace", "vm") and os.environ.get("PHPC_TRACE"):
    sys.stderr.write("phpc_native_0 native\n")
if mode == "vm" and os.environ.get("PHPC_VM_TRACE"):
    sys.stderr.write("phpc_vm vendor/laravel/framework/src/Illuminate/Foundation/Application.php\n"
                     "phpc_vm app/SeatPlan.php\n")
if len(sys.argv) > 3 and os.environ.get("APP_BASELINE_SAMPLES"):
    count = int(sys.argv[3]) - 1 - (mode == "short")
    Path(os.environ["APP_BASELINE_SAMPLES"]).write_text("".join(f"{1000 + i}\n" for i in range(count)))
sys.stdout.write(body)
"""


class FakeApp(baseline.App):
    framework = "laravel"

    def __init__(self, work, stock="", build="", vm=None):
        super().__init__(None, work)
        script = work / "fake.py"
        script.write_text(f"REQUESTS = {baseline.REQUESTS['laravel']!r}\n{FAKE}")
        command = [sys.executable, "-I", str(script)]
        self.env = {}
        self.variants = [baseline.Variant("stock", command, {"FAKE": stock}),
                         baseline.Variant("build", command, {"FAKE": build})]
        if vm is not None:
            self.variants.append(baseline.Variant("vm", command, {"FAKE": vm}, vm=True))


def record():
    return {"cold_ns": {}, "warm_ns": {}, "warm_process_ns": {}, "errors": []}


class Statistics(unittest.TestCase):
    def test_nearest_rank(self):
        values = list(range(1, 21))
        self.assertEqual(baseline.percentile(values, 0.95), 19)
        self.assertEqual(baseline.percentile([5], 0.95), 5)
        self.assertEqual(baseline.summarize([3, 1, 2]),
                         {"count": 3, "min": 1, "median": 2, "p95": 3, "max": 3})
        self.assertIsNone(baseline.summarize([]))


class Arguments(unittest.TestCase):
    def rejects(self, argv):
        with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            baseline.parse(argv)

    def test_private_output(self):
        with tempfile.TemporaryDirectory() as directory:
            existing = Path(directory) / "taken.json"
            existing.write_text("{}")
            vendor = ["--frameworks", "symfony", "--vendor", directory, "--php", sys.executable,
                      "--phpc", sys.executable]
            self.rejects(["--output", str(existing), *vendor])
            self.rejects(["--output", str(HERE / "samples.json"), *vendor])
            options = baseline.parse(["--output", f"{directory}/new.json", *vendor])
            self.assertEqual(options.frameworks, ["symfony"])

    def test_required_inputs(self):
        with tempfile.TemporaryDirectory() as directory:
            common = ["--output", f"{directory}/new.json", "--php", sys.executable, "--phpc", sys.executable]
            self.rejects([*common, "--frameworks", "laravel"])
            self.rejects([*common, "--frameworks", "wordpress"])
            self.rejects([*common, "--frameworks", "drupal", "--vendor", directory])
            self.rejects([*common, "--frameworks", "symfony", "--vendor", directory, "--cold", "0"])


class Checks(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.work = Path(self.directory.name)

    def tearDown(self):
        self.directory.cleanup()

    def test_matching_build_passes_and_counts_native_calls(self):
        app = FakeApp(self.work, build="trace")
        checks = app.check()
        self.assertEqual(set(checks), {"json", "html", "missing"})
        self.assertEqual(checks["json"]["build"], {"native_calls": 1})

    def test_vm_trace_counts_vendor_modules(self):
        checks = FakeApp(self.work, vm="vm").check()
        self.assertEqual(checks["json"]["vm"], {"native_calls": 1, "vm_modules": 1})
        self.assertEqual(checks["json"]["build"], {"native_calls": 0})

    def test_vm_without_module_trace_fails(self):
        with self.assertRaisesRegex(ValueError, "laravel vm json loaded no compiled vendor modules"):
            FakeApp(self.work, vm="trace").check()

    def test_vm_must_match_stock(self):
        with self.assertRaisesRegex(ValueError, "laravel vm json"):
            FakeApp(self.work, vm="differ").check()

    def test_only_vm_probe_traces_modules(self):
        build = baseline.Variant("build", ["x"], {"A": "1"}).traced()
        vm = baseline.Variant("vm", ["x"], {"A": "1"}, vm=True).traced()
        self.assertEqual(build.env, {"A": "1", "PHPC_TRACE": "1"})
        self.assertEqual(vm.env, {"A": "1", "PHPC_TRACE": "1", "PHPC_VM_TRACE": "1"})
        self.assertTrue(vm.vm)

    def test_stock_must_match_pin(self):
        with self.assertRaisesRegex(ValueError, "laravel stock json"):
            FakeApp(self.work, stock="differ").check()

    def test_build_must_match_stock(self):
        with self.assertRaisesRegex(ValueError, "laravel build json"):
            FakeApp(self.work, build="differ").check()

    def test_cold_output_change_fails(self):
        app = FakeApp(self.work)
        app.reference = {name: app.run(app.variants[0], name)[1] for name in baseline.REQUESTS["laravel"]}
        data = record()
        baseline.measure_cold(app, 2, data)
        self.assertEqual(len(data["cold_ns"]["json/build"]), 2)
        app.variants[1].env["FAKE"] = "differ"
        data = record()
        with self.assertRaisesRegex(ValueError, "cold json/build changed output"):
            baseline.measure_cold(app, 1, data)
        self.assertEqual(data["errors"][0]["case"], "json/build")

    def test_warm_discards_warmup_and_checks_sample_count(self):
        app = FakeApp(self.work)
        app.reference = {name: app.run(app.variants[0], name)[1] for name in baseline.REQUESTS["laravel"]}
        data = record()
        baseline.measure_warm(app, 1, 4, 2, data)
        self.assertEqual(data["warm_ns"]["json/stock"], [[1002, 1003, 1004, 1005]])
        app.variants[0].env["FAKE"] = "short"
        with self.assertRaisesRegex(ValueError, "warm json/stock failed"):
            baseline.measure_warm(app, 1, 4, 2, record())


class VMBuild(unittest.TestCase):
    """Command construction and failure handling for packaged VM executables."""

    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.work = Path(self.directory.name)
        (self.work / "app").mkdir()

    def tearDown(self):
        self.directory.cleanup()

    def app(self, cls, stderr="", status=1, laravel_http=False):
        # A fake phpc that records its arguments and fails with the given message.
        phpc = self.work / "phpc"
        phpc.write_text(f"#!{sys.executable}\nimport sys, pathlib\n"
                        f"pathlib.Path({str(self.work / 'args')!r}).write_text('\\n'.join(sys.argv[1:]))\n"
                        f"sys.stderr.write({stderr!r})\nsys.exit({status})\n")
        phpc.chmod(0o755)
        app = cls(SimpleNamespace(phpc=phpc, laravel_http=laravel_http), self.work)
        app.env, app.source = {}, self.work / "app"
        return app

    def test_command(self):
        self.assertEqual(baseline.vm_command(Path("/p/phpc"), Path("/s/main.php"), Path("/w/vm"), ["--laravel-http"]),
                         ["/p/phpc", "standalone", "--composer-vm", "--laravel-http", "/s/main.php", "/w/vm"])

    @unittest.skipUnless(sys.platform == "darwin", "VM variants are macOS only")
    def test_builds_per_framework(self):
        self.assertEqual(self.app(baseline.Laravel).vm_builds(), [("vm", [])])
        self.assertEqual(self.app(baseline.Laravel, laravel_http=True).vm_builds(),
                         [("vm", []), ("vm-http", ["--laravel-http"])])
        self.assertEqual(self.app(baseline.Symfony, laravel_http=True).vm_builds(), [("vm", [])])

    def test_success_returns_executable(self):
        app = self.app(baseline.Symfony, status=0)
        self.assertEqual(app.build_vm("vm", []), self.work / "vm")
        self.assertEqual((self.work / "args").read_text().split("\n"),
                         ["standalone", "--composer-vm", str(self.work / "app/main.php"), str(self.work / "vm")])

    def test_known_wordpress_blocker_is_recorded(self):
        message = f"phpc: main.php:48 unresolved include expression\nphpc: {baseline.WordPress.vm_blocker}\n"
        app = self.app(baseline.WordPress, message)
        self.assertIsNone(app.build_vm("vm", []))
        self.assertEqual(app.unsupported, {
            "wordpress vm": f"phpc standalone --composer-vm fails: {baseline.WordPress.vm_blocker}"})

    def test_other_failures_stop_the_framework(self):
        with self.assertRaisesRegex(ValueError, "exited 1: phpc: link failed"):
            self.app(baseline.WordPress, "phpc: link failed\n").build_vm("vm", [])
        # Laravel has no known blocker, so even the WordPress message is a failure.
        with self.assertRaisesRegex(ValueError, "no eligible vendor classes"):
            self.app(baseline.Laravel, f"phpc: {baseline.WordPress.vm_blocker}\n").build_vm("vm", [])


class WordPressStock(unittest.TestCase):
    def check(self, stdout, stderr=b"", status=0):
        app = baseline.WordPress(None, Path("."))
        app.check_stock("html", baseline.apps.Output(status, stdout, stderr))

    def test_pinned_page(self):
        page = baseline.WORDPRESS_BODY.encode()
        headers = b"200\ncontent-type: text/html; charset=UTF-8\nlink: <x>\n\n"
        self.check(headers + page)
        for stdout, stderr in [(headers + page.replace(b"SQLite", b"MySQL"), b""),
                               (headers.replace(b"text/html", b"text/plain") + page, b""),
                               (headers.replace(b"200", b"404", 1) + page, b""),
                               (headers + page, b"Warning\n")]:
            with self.assertRaises(ValueError):
                self.check(stdout, stderr)


if __name__ == "__main__":
    unittest.main()
