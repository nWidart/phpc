"""Contract checks for the dynamic microbenchmark, without a PHP toolchain."""
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import run


SOURCE = run.HERE / "dynamic.php"
PLAN = [
    {"function": "{closure}@7:108", "operation": "checked_add", "trace": "phpc_native_0"},
    {"function": "{closure}@8:173", "operation": "checked_mul", "trace": "phpc_native_1"},
]
PAIR = "phpc_native_1 native\nphpc_native_0 native\n"


class DynamicBuild(unittest.TestCase):
    def prepare(self, plan, extension):
        def compiler(cmd, **variables):
            if cmd[1] == "inspect":
                return json.dumps(plan).encode(), 0
            self.assertEqual(cmd[1], "build")
            # The dynamic row measures whatever the default build selects.
            self.assertEqual(variables, {})
            dest = cmd[-1]
            dest.mkdir()
            (dest / "main.php").touch()
            if extension:
                (dest / "native.so").touch()
            return b"", 42

        with tempfile.TemporaryDirectory() as tmp, patch.object(run, "invoke", compiler):
            report = {}
            cases = run.prepare(SOURCE, Path(tmp), "phpc", report)
            self.assertEqual(cases["stock"], ([], SOURCE))
            flags, script = cases["build"]
            self.assertEqual(flags, ["-d", f"extension={script.parent / 'native.so'}"] if extension else [])
            return report["builds"]["build"]["expected_build_trace"]

    def test_native_arrows_and_legacy_zend_build(self):
        self.assertEqual(self.prepare(PLAN, True), PAIR)
        self.assertEqual(self.prepare([], False), "")

    def test_artifacts_must_agree_with_inspection(self):
        for plan, extension in ((PLAN, False), ([], True)):
            with self.subTest(plan=plan), self.assertRaisesRegex(ValueError, "unexpected artifacts"):
                self.prepare(plan, extension)

    def test_partial_or_wrong_helpers_are_not_a_zend_control(self):
        for plan in (PLAN[:1], PLAN[::-1], [PLAN[0], PLAN[0]],
                     [dict(PLAN[0], function="add"), PLAN[1]]):
            with self.subTest(plan=plan), self.assertRaisesRegex(ValueError, "unexpected dynamic"):
                self.prepare(plan, True)

    def test_preflight_requires_multiply_then_add_in_both_batches(self):
        trace = self.prepare(PLAN, True)
        with patch.object(run, "warm") as warm:
            run.preflight("build", [], SOURCE, "plain", 50000, trace=trace)
            self.assertEqual(warm.call_args_list[0].args[3:], (257, 1, 1, PAIR * 514))
            self.assertEqual(warm.call_args_list[1].args[3:], (50000, 1, 1))

        for wrong in ("", "phpc_native_0 native\nphpc_native_1 native\n",
                      PAIR.replace("native\n", "fallback\n"), PAIR * 2):
            proc = subprocess.CompletedProcess([], 0, stdout=b"3\n", stderr=wrong.encode())
            with self.subTest(wrong=wrong), patch.object(run.subprocess, "run", return_value=proc):
                with self.assertRaisesRegex(ValueError, "expected stderr"):
                    run.cold([], SOURCE, trace)


class ArithmeticBuild(unittest.TestCase):
    def test_wrapper_builds_opt_out_of_the_default_cost_rule(self):
        builds = {}

        def compiler(cmd, **variables):
            self.assertEqual(cmd[1], "build")
            builds[cmd[-1].name] = variables
            cmd[-1].mkdir()
            (cmd[-1] / "main.php").touch()
            (cmd[-1] / "native.so").touch()
            return b"", 42

        with tempfile.TemporaryDirectory() as tmp, patch.object(run, "invoke", compiler):
            run.prepare(run.HERE / "arithmetic.php", Path(tmp), "phpc", {})
        self.assertEqual(builds, {name: {"PHPC_COST_MODEL": "0"} for name in ("wrappers", "batch")})


if __name__ == "__main__":
    unittest.main()
