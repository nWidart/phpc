"""Negative controls for the application parity driver. No compiler required."""

import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import run


class RunnerTest(unittest.TestCase):
    def test_bad_stock_cannot_be_its_own_oracle(self):
        with patch.object(run, "invoke", return_value=run.Output(255)):
            with self.assertRaisesRegex(ValueError, "control stock"):
                run.check_cases("control", "stock", [], None, {})

    def test_mismatch_in_each_channel_fails(self):
        stock = [expected for _, expected in run.CASES["control"]]
        for edit in (dict(status=0), dict(stdout=b" "), dict(stderr=b"unknown hall")):
            with self.subTest(edit=edit), patch.object(
                run, "invoke", side_effect=[stock[0], stock[1]._replace(**edit)]
            ):
                with self.assertRaisesRegex(ValueError, "control build"):
                    run.check_cases("control", "build", [], None, {}, stock)

    def test_zend_only_or_missing_vm_dispatch_cannot_pass(self):
        _, expected = run.CASES["symfony"][0]
        for trace, missing in [(b"phpc_vm vendor/test.php\n", "native"),
                               (b"phpc_native_0 native\n", "vendor VM")]:
            with self.subTest(trace=trace), patch.object(
                run, "invoke", return_value=expected._replace(stderr=trace)
            ):
                with self.assertRaisesRegex(ValueError, "missing " + missing):
                    run.check_trace("symfony", "vm", [], None, {})

    def test_unreviewed_phpunit_source_is_rejected_before_setup(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            tests = root / "tests/Config"
            tests.mkdir(parents=True)
            (tests / "RepositoryTest.php").write_text("<?php exit(1);")
            options = run.argparse.Namespace(laravel_source=root)
            with self.assertRaisesRegex(ValueError, "unreviewed"):
                run.run_suite("upstream", options, root)

    def test_composer_bootstrap_is_not_a_twig_vm_hit(self):
        _, expected = run.CASES["twig"][0]
        trace = b"phpc_native_0 native\nphpc_vm vendor/autoload.php\n"
        with patch.object(run, "invoke", return_value=expected._replace(stderr=trace)):
            with self.assertRaisesRegex(ValueError, "missing vendor VM"):
                run.check_trace("twig", "vm", [], None, {})

    def test_twig_requires_transitive_pins_and_dist_references(self):
        packages = json.loads((run.HERE / "twig-dependencies/composer.lock").read_bytes())["packages"]
        transitive = next(p for p in packages if p["name"] != "twig/twig")
        run.twig_versions(packages)
        with self.assertRaisesRegex(ValueError, "Twig installation"):
            run.twig_versions([p for p in packages if p != transitive])
        transitive["dist"]["reference"] = "different"
        with self.assertRaisesRegex(ValueError, "Twig installation"):
            run.twig_versions(packages)

    def test_twig_rejects_missing_or_regenerated_cache_even_when_output_matches(self):
        for corrupt in ("missing", "error", "warm"):
            results = iter(expected for _, expected in run.CASES["twig"])

            def render(cmd, work, env):
                cache = Path(env["PHPC_STATE_DIR"]) / "template.php"
                if cmd == ["hall", "10"] and corrupt != "missing":
                    cache.write_bytes(b"cold")
                if (corrupt == "error" and cmd[0] == "missing" or
                        corrupt == "warm" and cmd == ["hall", "12"]):
                    cache.write_bytes(b"regenerated")
                return next(results)

            with self.subTest(corrupt=corrupt), patch.object(run, "execute", side_effect=render):
                with self.assertRaisesRegex(ValueError, "compiled Twig|reused Twig"):
                    run.check_cases("twig", "stock", [], None, {})

    def test_private_settings_are_not_inherited(self):
        with patch.dict("os.environ", {"APP_KEY": "original", "COMPOSER_AUTH": "original",
                                       "PHPC_TRACE": "1", "DATABASE_URL": "original"}):
            env = run.environment(Path("/fixture"))
            self.assertNotIn("original", env.values())
            self.assertNotIn("PHPC_TRACE", env)
            self.assertEqual(env["COMPOSER_DISABLE_NETWORK"], "1")


if __name__ == "__main__":
    unittest.main()
