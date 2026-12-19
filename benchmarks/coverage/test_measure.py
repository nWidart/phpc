"""Offline checks for attribution, denominators and failure handling."""
from collections import Counter
import os
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch

import measure


class Attribution(unittest.TestCase):
    def test_vendor_opt_in_is_limited_to_psr7_entries(self):
        default = {"default": {"PHPC_COST_MODEL": "0"}, "cost_model": {"PHPC_COST_MODEL": "1"}}
        for entry in ("control.php", *measure.ENTRIES):
            self.assertEqual(dict(measure.policies(entry, False)), default)
            expected = default.copy()
            if entry in ("targets.php", "psr7.php"):
                expected["guzzle"] = {"PHPC_COST_MODEL": "0", "PHPC_NATIVE_VENDOR": "guzzlehttp/psr7"}
            self.assertEqual(dict(measure.policies(entry, True)), expected)

    def setUp(self):
        events = (b"coverage\t/tree/app.php\t12\tprice\n"
                  b"phpc_native_0 native\n"
                  b"coverage\t/tree/app.php\t12\tprice\n"
                  b"phpc_native_0 fallback\n"
                  b"coverage\t/tree/app.php\t19\tdecode\n"
                  b"phpc_native_1 replay\n"
                  b"coverage\t/tree/vendor/lib/src/B.php\t8\tB::price\n"
                  b"coverage\t/other/lib.php\t12\tprice\n")
        self.calls, self.traces = measure.parse_events(events, Path("/tree"))
        self.kernels = {0: ("app.php", 12, "price"), 1: ("app.php", 19, "decode")}

    def test_native_uses_all_stock_calls_and_replay_is_no_second_attempt(self):
        result = measure.coverage("app.php", self.calls, self.kernels, self.traces)
        groups = result["groups"]
        self.assertEqual(groups["total"], dict(distinct=4, selected=2, calls=5, native=1,
                                               fallback=1, replay=1, attempts=2,
                                               native_share=1/5, fallback_rate=1/2))
        self.assertEqual(groups["app"]["native_share"], 1/3)
        for group in ("vendor", "unknown"):
            self.assertEqual(groups[group]["calls"], 1)
            self.assertEqual(groups[group]["native_share"], 0)
            self.assertIsNone(groups[group]["fallback_rate"])

    def test_no_helpers_is_valid_and_empty_groups_have_no_rates(self):
        stock = Counter({("app.php", 12, "price"): 3})
        groups = measure.coverage("app.php", stock, {}, Counter())["groups"]
        self.assertEqual(groups["app"]["native_share"], 0)
        self.assertIsNone(groups["app"]["fallback_rate"])
        self.assertIsNone(groups["vendor"]["native_share"])

    def test_missing_unknown_and_excess_dispatch_fail(self):
        for traces in (Counter(), self.traces + Counter({(0, "native"): 1}),
                       self.traces + Counter({(2, "native"): 1})):
            with self.assertRaises(ValueError):
                measure.coverage("app.php", self.calls, self.kernels, traces)

    def test_wrong_file_line_or_name_cannot_claim_coverage(self):
        for location in [("other.php", 12, "price"), ("app.php", 13, "price"),
                         ("app.php", 12, "B::price")]:
            with self.assertRaises(ValueError):
                measure.coverage("app.php", self.calls, {**self.kernels, 0: location}, self.traces)

    def test_selected_closures_cannot_be_distinguished_by_line_alone(self):
        key = ("app.php", 5, "C::{closure}")
        with self.assertRaises(ValueError):
            measure.coverage("app.php", Counter({key: 1}), {0: key}, Counter({(0, "native"): 1}))

    def test_missing_duplicate_and_ambiguous_mappings_fail(self):
        first = b"phpc_native_0 price (app.php:12)\n"
        summary = b"1 packages, 2 files, 2 native functions\n"
        for log in (first, first + summary, first + first + summary,
                    first + b"phpc_native_1 price (app.php:12)\n" + summary):
            with self.assertRaises(ValueError):
                measure.parse_build(log)

    def test_unexpected_stderr_fails(self):
        for line in (b"Warning: unexpected\n", b"coverage\tbad\n", b"phpc_native_1 success\n"):
            with self.assertRaises(ValueError):
                measure.parse_events(line, Path("/tree"))


class ClosureAttribution(unittest.TestCase):
    def setUp(self):
        self.stock = Counter({("targets.php", 18, "{closure}"): 3,
                              ("vendor/lib.php", 18, "{closure}"): 2})
        self.kernels = measure.parse_build(
            b"phpc_native_0 {closure}@18:310 (targets.php:18)\n"
            b"9 packages, 547 files, 1 native functions\n")

    def test_targets_arrow_keeps_stock_rows_and_embedded_mapping(self):
        traces = Counter({(0, "native"): 3})
        result = measure.coverage("targets.php", self.stock, self.kernels, traces)
        app, vendor = result["functions"]
        self.assertEqual((app["function"], app["kernel"], app["native"]), ("{closure}", 0, 3))
        self.assertIsNone(vendor["kernel"])
        self.assertEqual(result["groups"]["total"]["native_share"], 3/5)
        self.assertEqual(self.kernels[0], ("targets.php", 18, "{closure}@18:310"))

    def test_selected_arrow_requires_exact_dispatch_counts(self):
        for count in (0, 2, 4):
            with self.subTest(count=count), self.assertRaisesRegex(ValueError, "dispatch count"):
                measure.coverage("targets.php", self.stock, self.kernels,
                                 Counter({(0, "native"): count}))

    def test_invalid_identity_cannot_claim_matching_events(self):
        for key in [("targets.php", 18, "{closure}"), ("targets.php", 18, "{closure}@17:310"),
                    ("targets.php", 18, "{closure}@18:303"), ("targets.php", 18, "{closure}@18:310x"),
                    ("vendor/lib.php", 18, "{closure}@18:310")]:
            count = self.stock[key[0], key[1], "{closure}"]
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, "closure"):
                measure.coverage("targets.php", self.stock, {0: key}, Counter({(0, "native"): count}))

    def test_selected_arrow_cannot_silently_miss_scoped_calls(self):
        stock = Counter({("targets.php", 18, "C::{closure}"): 3})
        with self.assertRaisesRegex(ValueError, "closure scope"):
            measure.coverage("targets.php", stock, self.kernels, Counter())

    def test_block_closure_needs_unique_source_even_with_one_helper_and_one_call(self):
        prefix = "<?php\n/* fn(é) */ $f = ".encode()
        block = b"function /* comment */ (int $x): int { return $x + 1; };"
        stock = Counter({("app.php", 2, "{closure}"): 1})
        kernels = {0: ("app.php", 2, f"{{closure}}@2:{len(prefix)}")}
        traces = Counter({(0, "native"): 1})
        with tempfile.TemporaryDirectory() as tmp, patch.object(measure, "APPS", Path(tmp)):
            path = measure.APPS / "app.php"
            path.write_bytes(prefix + block + b"echo $f(1);")
            result = measure.coverage("app.php", stock, kernels, traces)
            self.assertEqual(result["groups"]["app"]["native"], 1)
            # The second closure is uncalled and lacks an integer signature.
            for other in (b"fn($x) => $x", b"function () {}", b"function &() { return $x; }"):
                path.write_bytes(prefix + block + b"$unused = " + other + b"; echo $f(1);")
                with self.subTest(other=other), self.assertRaisesRegex(ValueError, "ambiguous"):
                    measure.coverage("app.php", stock, kernels, traces)

            second = prefix + block + b"$g = "
            path.write_bytes(second + b"fn(int $x): int => $x + 2; echo $f(1), $g(1);")
            kernels[1] = ("app.php", 2, f"{{closure}}@2:{len(second)}")
            traces[1, "native"] = 1
            with self.assertRaisesRegex(ValueError, "ambiguous"):
                measure.coverage("app.php", stock + stock, kernels, traces)


class FailureControls(unittest.TestCase):
    def test_outside_files_remain_distinct_and_never_receive_app_credit(self):
        events = (b"coverage\t/tree/../a.php\t12\tprice\n"
                  b"coverage\t/other/a.php\t12\tprice\n")
        calls, traces = measure.parse_events(events, Path("/tree"))
        groups = measure.coverage("a.php", calls, {}, traces)["groups"]
        self.assertEqual(groups["unknown"]["distinct"], 2)
        self.assertEqual(groups["app"]["calls"], 0)

    def test_environment_cannot_enable_cost_model_in_default_build(self):
        command = [sys.executable, "-c", "import os; print(os.getenv('PHPC_COST_MODEL'))"]
        with patch.dict(os.environ, PHPC_COST_MODEL="1"):
            self.assertEqual(measure.run(command).stdout, b"None\n")
            self.assertEqual(measure.run(command, PHPC_COST_MODEL="1").stdout, b"1\n")

    def test_wrong_output_and_nonzero_exit_block_even_valid_trace(self):
        command = [sys.executable, "-c",
                   "import sys; print('phpc_native_0 native', file=sys.stderr); print('ok')"]
        with self.assertRaisesRegex(ValueError, "stdout drift"):
            measure.observe(command, Path("/tree"), "app.php", b"wrong\n")
        command[-1] += "; sys.exit(7)"
        with self.assertRaisesRegex(RuntimeError, "exited 7"):
            measure.observe(command, Path("/tree"), "app.php", b"ok\n")

    def test_call_drift_and_observer_effect_block_reporting(self):
        stock = Counter({("app.php", 12, "price"): 1})
        trace = Counter({(0, "native"): 1})
        build = b"phpc_native_0 price (app.php:12)\n1 packages, 2 files, 1 native functions\n"
        for observations, error in [([(Counter(), trace)], "call counts changed"),
                                    ([(stock, trace), (Counter(), Counter())], "changed dispatch")]:
            output = patch.object(measure, "check_clean", side_effect=[build, b"ok"])
            observe = patch.object(measure, "observe", side_effect=observations)
            with patch.object(measure, "run"), output, observe, self.assertRaisesRegex(ValueError, error):
                measure.measure("phpc", "observer", "app.php", b"ok", stock, Path("out"), {}, False)


class CheckoutReplay(unittest.TestCase):
    def test_invalid_json_replays_decoder_without_another_attempt(self):
        repo = measure.HERE.parents[1]
        compiler = repo / "target/release/phpc"
        if not compiler.is_file() or not (measure.APPS / "vendor/autoload.php").is_file():
            self.skipTest("build release phpc and install the locked Composer fixtures")
        # Reuse the checkout functions without starting the batch CLI.
        checkout = (repo / "examples/checkout/checkout.php").read_text()
        functions, boundary, _ = checkout.partition("const MAX_RECORD_BYTES")
        self.assertTrue(boundary)
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp).resolve()
            src = base / "src"
            shutil.copytree(measure.APPS, src)
            (src / "replay.php").write_text(functions + """
require __DIR__.'/vendor/autoload.php';
try { orderResponse('{'); } catch (JsonException $error) { echo $error->getMessage(); }
""")
            observer = base / "observer.so"
            measure.compile_observer(observer)
            with patch.object(measure, "APPS", src):
                result = measure.compare(compiler, observer, "replay.php", base, False)
        for mode in ("default", "cost_model"):
            app = result[mode]["groups"]["app"]
            self.assertEqual((app["calls"], app["attempts"], app["fallback"], app["replay"]),
                             (2, 1, 1, 1))


if __name__ == "__main__":
    unittest.main()
