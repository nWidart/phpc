"""Offline checks for nightly scheduling, history, and release certificates."""
from contextlib import redirect_stdout
import io
import json
import os
import subprocess
import tempfile
import unittest
from unittest.mock import patch
import zipfile

import certify
from certify import evidence
import history
import test_reviewed


SHA = 'a' * 40
REPO = 'example/phpc'


class Certification(unittest.TestCase):
    def setUp(self):
        # The public census of synthetic Linux reports for the whole registry:
        # first selections pass, second batches keep their reviewed exceptions.
        fixture = test_reviewed.ReviewedTests()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        commit, total = evidence.RELEASES[certify.VERSION]
        fixture.pins.update({f'other-{i}.phpt': 'a' * 64 for i in range(total - len(fixture.pins))})
        self.data = fixture.census()
        self.assertEqual((self.data['compiler_revision'], self.data['status']), (SHA, 'ok'))
        # The first row is an ordinary pass that later tests relabel.
        rows = self.data['results']
        self.assertEqual((rows[0]['outcome'], rows[0]['selection']), ('pass', 'upstream'))

    def test_complete(self):
        result = certify.certificate(self.data, SHA)
        # 313 second-batch rows are reviewed exceptions without credit.
        self.assertEqual(result['matches'], sum(s.size for s in evidence.SELECTIONS.values()) - 8 - 313)
        self.assertEqual((result['paths'], result['refusals'], result['known_failures'],
                          result['expectation_only']), (9580, 257, 20, 28))

    def test_reviewed_exceptions_are_never_counted_as_matches(self):
        rows = self.data["results"]
        for row in rows:
            if row["test"] in certify.reviewed.DUMPS:
                row.update(outcome="expectation_only", vm="FAIL", embedded="FAIL")
            if row["test"] in certify.reviewed.REJECTIONS:
                row.update(outcome="harness_error", vm="FAIL", embedded="FAIL")
            if row["test"] in certify.reviewed.UNEXECUTED:
                row.update(outcome=certify.reviewed.UNEXECUTED[row["test"]][0], run=None, vm=None,
                           embedded=None)
        outcomes = {r["test"]: r["outcome"] for r in rows}
        self.data.update(evidence.summarize(range(self.data["verified_coverage"]["total"]), outcomes))
        result = certify.certificate(self.data, SHA)
        self.assertLess(result["matches"], len(rows))
        self.assertEqual(result["matches"], sum(v == "pass" for v in outcomes.values()))

    def test_upstream_xfail_is_never_counted_as_a_match(self):
        rows = self.data["results"]
        passes = self.data["counts"]["pass"]
        path = rows[0]["test"]
        rows[0]["outcome"] = "xfail"
        total = self.data["verified_coverage"]["total"]
        self.data.update(evidence.summarize(range(total), {r["test"]: r["outcome"] for r in rows}))
        with self.assertRaisesRegex(ValueError, "XFAIL"):
            certify.certificate(self.data, SHA)
        with patch.dict(evidence.XFAILS, {path: evidence.Xfail("e" * 64, "reviewed")}):
            self.assertEqual(certify.certificate(self.data, SHA)["matches"], passes - 1)
            # Relabeling the reviewed XFAIL as a pass, with matching totals, still fails.
            relabeled = [dict(rows[0], outcome="pass"), *rows[1:]]
            totals = evidence.summarize(range(total), {r["test"]: r["outcome"] for r in relabeled})
            with self.assertRaisesRegex(ValueError, "relabeled upstream XFAIL"):
                certify.certificate(dict(self.data, results=relabeled, **totals), SHA)
            with self.assertRaisesRegex(ValueError, "XFAIL"):
                certify.certificate(dict(self.data, results=[dict(rows[0], vm="FAIL"), *rows[1:]]), SHA)

    def test_unseeded_diagnostic_is_never_counted_as_a_match(self):
        rows = self.data["results"]
        passes = self.data["counts"]["pass"]
        path = rows[0]["test"]
        rows[0].update(outcome="diagnostic_only", vm="FAIL")
        total = self.data["verified_coverage"]["total"]
        self.data.update(evidence.summarize(range(total), {r["test"]: r["outcome"] for r in rows}))
        with self.assertRaisesRegex(ValueError, "unseeded diagnostic"):
            certify.certificate(self.data, SHA)
        with patch.dict(evidence.UNSEEDED, {path: evidence.Unseeded("e" * 64, "value")}):
            self.assertEqual(certify.certificate(self.data, SHA)["matches"], passes - 1)
            chance = [dict(rows[0], vm="PASS"), *rows[1:]]
            self.assertEqual(certify.certificate(dict(self.data, results=chance), SHA)["matches"],
                             passes - 1)
            # Relabeling the chance match as a pass, with recomputed totals, still fails.
            relabeled = [dict(rows[0], outcome="pass", vm="PASS"), *rows[1:]]
            totals = evidence.summarize(range(total), {r["test"]: r["outcome"] for r in relabeled})
            with self.assertRaisesRegex(ValueError, "unseeded diagnostic"):
                certify.certificate(dict(self.data, results=relabeled, **totals), SHA)
            for edit in (dict(vm=None), dict(unexpected=True)):
                with self.subTest(edit=edit), self.assertRaises(ValueError):
                    certify.certificate(dict(self.data, results=[dict(rows[0], **edit), *rows[1:]]), SHA)

    def test_missing_duplicate_unexpected_or_wrong_build(self):
        rows = self.data['results']
        for values in (dict(compiler_revision='d' * 40), dict(status='regression'), dict(selections=[]),
                       dict(results=rows[1:]), dict(results=rows + [rows[0]]), dict(counts={}),
                       dict(provenance='external'), dict(sdk='macos'), dict(verified_coverage={})):
            with self.assertRaises(ValueError):
                certify.certificate(dict(self.data, **values), SHA)
        for change in (dict(embedded=None), dict(unexpected=True), dict(selection='wrong'),
                       dict(outcome='skip'), dict(outcome='harness_error', vm='FAIL', embedded='FAIL'),
                       dict(outcome='skip', run=None, vm=None, embedded=None)):
            with self.assertRaises(ValueError):
                certify.certificate(dict(self.data, results=[dict(rows[0], **change), *rows[1:]]), SHA)
        # A reviewed skip must keep its reviewed outcome and stay unexecuted.
        skipped = next(i for i, row in enumerate(rows) if row['test'] in certify.reviewed.UNEXECUTED)
        outcome = certify.reviewed.UNEXECUTED[rows[skipped]['test']][0]
        other = 'unsupported' if outcome == 'skip' else 'skip'
        for change in (dict(outcome=other, run=None, vm=None, embedded=None),
                       dict(outcome=outcome, run='PASS', vm=None, embedded=None)):
            results = list(rows)
            results[skipped] = dict(rows[skipped], **change)
            with self.assertRaises(ValueError):
                certify.certificate(dict(self.data, results=results), SHA)


@patch.dict(os.environ, GITHUB_REPOSITORY=REPO, GITHUB_SHA=SHA, GITHUB_SERVER_URL='https://github.com',
            GITHUB_RUN_ID='123')
class History(unittest.TestCase):
    def test_only_a_verified_unchanged_schedule_skips(self):
        base = dict(revision=SHA)
        self.assertEqual(history.plan('schedule', SHA, base), (False, SHA))
        self.assertTrue(history.plan('schedule', 'b' * 40, base)[0])
        self.assertTrue(history.plan('schedule', SHA, None)[0])
        self.assertTrue(history.plan('workflow_dispatch', SHA, base)[0])

    @patch.object(history, "open_incidents")
    @patch.object(history, "latest")
    def test_schedule_retries_unreadable_history_and_failed_rechecks(self, latest, incidents):
        with tempfile.NamedTemporaryFile(mode="r") as output, redirect_stdout(io.StringIO()):
            with patch.dict(os.environ, GITHUB_EVENT_NAME="schedule", GITHUB_OUTPUT=output.name):
                latest.side_effect = [ValueError(), dict(revision=SHA), dict(revision=SHA)]
                incidents.side_effect = [["42"], []]
                for _ in range(3):
                    history.main("plan")
            self.assertEqual(output.read().splitlines(), [
                "run=true", "previous=", "run=true", f"previous={SHA}", "run=false", f"previous={SHA}"
            ])

    @patch.object(history, 'api')
    def test_history_provenance(self, api):
        item = dict(id=1, created_at='2026-12-19', expired=False,
                    workflow_run=dict(id=2, head_branch='main', head_sha=SHA))
        run = dict(path=history.WORKFLOW, id=2, head_branch='main', head_sha=SHA, event='schedule',
                   conclusion='success', head_repository=dict(full_name=REPO))
        items = json.dumps(dict(artifacts=[item]))
        for change in (dict(event='pull_request'), dict(head_repository=dict(full_name='other/fork')),
                       dict(path='unrelated'), dict(conclusion='failure'), dict(head_sha='b' * 40)):
            api.side_effect = [items, json.dumps(dict(run, **change))]
            self.assertIsNone(history.latest())
        for sha in (SHA, 'b' * 40):
            stream = io.BytesIO()
            with zipfile.ZipFile(stream, 'w') as archive:
                archive.writestr('verified.json', json.dumps(dict(
                    revision=sha, matches=100, paths=101, total=21720, version='8.4.29')))
            api.side_effect = [items, json.dumps(run), stream.getvalue()]
            if sha == SHA:
                self.assertEqual(history.latest()['revision'], SHA)
            else:
                with self.assertRaises(ValueError):
                    history.latest()

    @patch.object(history, "open_incidents")
    def test_release_requires_recovery(self, incidents):
        incidents.return_value = ["42"]
        with self.assertRaises(SystemExit):
            history.main("release")
        incidents.return_value = []
        history.main("release")

    @patch.object(history, 'api')
    @patch.object(subprocess, 'check_output')
    def test_incident_lifecycle(self, find, api):
        find.return_value = ''
        history.track('failure', 'b' * 40)
        self.assertEqual(api.call_args.args[0], 'issues')
        self.assertIn('compare/' + 'b' * 40 + '...' + SHA, api.call_args.args[-1])
        find.return_value = '42\n'
        history.track('failure', '')
        self.assertEqual(api.call_args.args[0], 'issues/42/comments')
        api.return_value = json.dumps(dict(object=dict(sha='d' * 40)))
        history.track('success', '')
        self.assertEqual(api.call_args.args, ('git/ref/heads/main',))
        api.return_value = json.dumps(dict(object=dict(sha=SHA)))
        history.track('success', '')
        self.assertEqual(api.call_args.args, ('issues/42', '-X', 'PATCH', '-f', 'state=closed'))


if __name__ == '__main__':
    unittest.main()
