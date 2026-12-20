"""Controls for the complete transcript evidence of the 20 script reads."""
from collections import Counter
import re
import sys
import unittest

from transcripts import HERE, MODES, PINS, STAGES, check, manifest

sys.path.insert(0, str(HERE.parents[1]))
import phpt  # noqa: E402
from verdicts import totals  # noqa: E402

BASE = "/private/tmp/scratch.AbCdEfGh/phpt-a1b2c3d4"
WARNING = (b"\nWarning: fopen(/__phpc__/Zend/tests/%s.php): Failed to open stream: "
           b"operation failed in /__phpc__/Zend/tests/%s.php on line 2\n")


def transcripts(name, tail=b"bool(true)\nDone\n", code=0, stderr=b"", base=BASE):
    stem = name.rsplit("/", 1)[1][:-5].encode()
    stock = b"resource(5) of type (stream)\nin %s/work/Zend/tests/%s.php\n" % (base.encode(), stem)
    target = (code, WARNING % (stem, stem) + tail, stderr)
    return dict(stock=(0, stock, b""), run=(0, stock, b""), vm=target, embedded=target)


def digests(name, outcomes, base=BASE, sha256=None):
    sha256 = sha256 or manifest()[name]
    return {stage: phpt.transcript_digest(outcomes[stage], base, sha256, stage) for stage in STAGES}


def row(name, observed=None):
    return dict(test=name, sha256=manifest()[name], status="FAIL", verdict="FAIL", stock_exit=0,
                run="PASS", vm="FAIL", embedded="FAIL", expectations=dict(vm="DIFFER", embedded="DIFFER"),
                reason="vm stdout byte 0, stock b'', got b'' | embedded stdout byte 0, stock b'', got b''",
                transcripts=observed or digests(name, transcripts(name)))


def report(rows, **fields):
    runtime = dict(version="8.4.29", os="Darwin", machine="arm64", int_size=8, zts=False, debug=False,
                   modules={"core": "8.4.29"}, libraries={"pcre": "10.44", "timezone": "2026.1"},
                   php_sha256="1" * 64, opcache_sha256="2" * 64, php_config_sha256="3" * 64)
    sdk = dict(version="phpc-test-v2", runtime=runtime, libphpc_sha256="4" * 64,
               registry_sha256="5" * 64, producer_sha256="6" * 64)
    statuses = Counter(r["status"] for r in rows)
    data = dict(php="/sdk/bin/php", version="8.4.29", phpc="/bin/phpc", phpc_sha256="7" * 64, root="/src",
                local=False, files=False, auto_extensions=False, allow_unlimited_memory=False, jobs=1,
                timeout=30, runtime=runtime, sdk=sdk, baseline="sdk", compiler_revision=None,
                transcript_digests=True, results=rows, verdicts=totals(rows),
                summary=dict(selected=len(rows), **{s: statuses[s] for s in ("PASS", "FAIL", "SKIP", "UNSUPPORTED")}),
                modes={m: {s: sum(r.get(m) == s for r in rows) for s in ("PASS", "FAIL")} for m in MODES},
                pack_diagnostics=dict(MATCH=0, DIFFER=0))
    return dict(data, **fields)


# Synthetic pins: the reviewed failure for each name is the default transcript.
SYNTHETIC = {name: tuple(digests(name, transcripts(name))[s] for s in STAGES) for name in PINS}


class Evidence(unittest.TestCase):
    def rejects(self, data, message):
        with self.assertRaisesRegex(ValueError, message):
            check(data, SYNTHETIC)

    def edited(self, name="Zend/tests/017.phpt", **changes):
        rows = [row(n) for n in PINS]
        target = next(r for r in rows if r["test"] == name)
        target.update(changes)
        return report(rows)

    def test_pins_cover_the_twenty_manifest_entries(self):
        self.assertEqual(len(PINS), 20)
        self.assertLessEqual(PINS.keys(), manifest().keys())
        for values in PINS.values():
            self.assertEqual(len(set(values)), len(STAGES))
            self.assertTrue(all(re.fullmatch("[0-9a-f]{64}", v) for v in values))

    def test_exact_reviewed_failures_are_kept_as_failures(self):
        outcomes = check(report([row(n) for n in PINS]), SYNTHETIC)
        self.assertEqual(set(outcomes.values()), {"reviewed_failure"})
        # The synthetic transcripts are not the reviewed ones.
        with self.assertRaisesRegex(ValueError, "stock transcript differs"):
            check(report([row(n) for n in PINS]))

    def test_only_the_exact_ephemeral_root_is_replaced(self):
        name = "Zend/tests/008.phpt"
        other = "/var/folders/xy/T/phpt-zz99yy88"
        moved = digests(name, transcripts(name, base=other), base=other)
        self.assertEqual(moved, digests(name, transcripts(name)))
        self.assertEqual(check(self.edited(name, transcripts=moved), SYNTHETIC)[name], "reviewed_failure")
        # A path that only resembles the root is a real difference.
        near = digests(name, transcripts(name, base=BASE + "x"))
        self.rejects(self.edited(name, transcripts=near), "stock transcript differs")

    def test_changed_suffix_after_an_identical_warning_fails(self):
        name = "Zend/tests/settype_int.phpt"
        for tail in (b"bool(true)\nDone", b"bool(true)\nDone\n\n", b"bool(false)\nDone\n"):
            outcomes = transcripts(name, tail)
            for stage in ("vm", "embedded"):
                observed = dict(digests(name, transcripts(name)), **{stage: digests(name, outcomes)[stage]})
                with self.subTest(tail=tail, stage=stage):
                    self.rejects(self.edited(name, transcripts=observed), f"{stage} transcript differs")

    def test_exit_and_stderr_are_bound(self):
        name = "Zend/tests/get_resource_id.phpt"
        for changed in (dict(code=255), dict(stderr=b"phpc: error\n")):
            observed = digests(name, transcripts(name, **changed))
            with self.subTest(**changed):
                self.rejects(self.edited(name, transcripts=observed), "vm transcript differs")

    def test_test_hash_and_stage_are_bound(self):
        name = "Zend/tests/019.phpt"
        self.rejects(self.edited(name, sha256="0" * 64), "test hash differs")
        foreign = digests(name, transcripts(name), sha256="0" * 64)
        self.rejects(self.edited(name, transcripts=foreign), "stock transcript differs")
        observed = digests(name, transcripts(name))
        swapped = dict(observed, vm=observed["embedded"], embedded=observed["vm"])
        self.rejects(self.edited(name, transcripts=swapped), "vm transcript differs")

    def test_modes_and_missing_evidence_fail_closed(self):
        name = "Zend/tests/offset_array.phpt"
        observed = digests(name, transcripts(name))
        partial = dict(vm="PASS", status="FAIL", expectations=dict(embedded="DIFFER"),
                       reason="embedded stdout byte 0, stock b'', got b''")
        self.rejects(self.edited(name, **partial), "unexpected modes or verdict")
        self.rejects(self.edited(name, verdict="EXPECTATION_MATCH",
                                 expectations=dict(vm="MATCH", embedded="MATCH")), "unexpected modes or verdict")
        missing = {k: v for k, v in observed.items() if k != "embedded"}
        self.rejects(self.edited(name, transcripts=missing), "incomplete transcript evidence")
        self.rejects(self.edited(name, transcripts={k: v for k, v in observed.items() if k != "stock"}),
                     "invalid transcript digests")
        self.rejects(self.edited(name, transcripts=dict(observed, vm="z" * 64)), "invalid transcript digests")
        rows = [row(n) for n in PINS if n != name]
        self.rejects(report(rows), "does not cover")

    def test_genuine_fix_keeps_its_strict_pass(self):
        name = "Zend/tests/offset_bool.phpt"
        fixed = dict(status="PASS", verdict="PASS", vm="PASS", embedded="PASS")
        rows = [row(n) for n in PINS]
        target = next(r for r in rows if r["test"] == name)
        for key in ("expectations", "reason"):
            del target[key]
        target.update(fixed, transcripts=digests(name, dict(transcripts(name), vm=(0, b"ok", b""),
                                                            embedded=(0, b"ok", b""))))
        self.assertEqual(check(report(rows), SYNTHETIC)[name], "pass")

    def test_pass_with_a_pinned_failure_transcript_is_a_contradiction(self):
        name = "Zend/tests/settype_string.phpt"
        failing = digests(name, transcripts(name))
        fixed = digests(name, dict(transcripts(name), vm=(0, b"ok", b""), embedded=(0, b"ok", b"")))
        for stale in ((), ("vm",), ("embedded",), ("vm", "embedded")):
            rows = [row(n) for n in PINS]
            target = next(r for r in rows if r["test"] == name)
            del target["expectations"], target["reason"]
            observed = dict(fixed, **{stage: failing[stage] for stage in stale})
            target.update(vm="PASS", embedded="PASS", status="PASS", verdict="PASS", transcripts=observed)
            with self.subTest(stale=stale):
                if stale:
                    self.rejects(report(rows), f"{stale[0]} passed with the reviewed failure transcript")
                else:
                    self.assertEqual(check(report(rows), SYNTHETIC)[name], "pass")
        target["transcripts"] = {k: v for k, v in fixed.items() if k != "run"}
        self.rejects(report(rows), "invalid transcript digests")

    def test_report_identity(self):
        rows = [row(n) for n in PINS]
        self.rejects(report([{k: v for k, v in r.items() if k != "transcripts"} for r in rows],
                            transcript_digests=None), "invalid transcript digest policy")
        legacy = report([{k: v for k, v in r.items() if k != "transcripts"} for r in rows])
        del legacy["transcript_digests"]
        self.rejects(legacy, "missing transcript digests")
        self.rejects(report(rows, baseline="host"), "invalid runtime baseline|not a relocatable")
        extra = dict(row("Zend/tests/008.phpt"), test="Zend/tests/unpinned.phpt")
        self.rejects(report(rows + [extra]), "does not cover")


if __name__ == "__main__":
    unittest.main()
