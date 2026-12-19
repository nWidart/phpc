import json
from pathlib import Path
import tempfile
import unittest

from report import render


class Reports(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)

    def write(self, name, data):
        path = self.root / name
        path.parent.mkdir(exist_ok=True)
        path.write_text(json.dumps(data))

    def test_comparison(self):
        stats = dict(p50=20, p95=30)
        rows = [dict(name='stock', verdict='slower', base=dict(p50=10, p95=12),
                     head=stats, ratio=2, band=.05),
                dict(name='<new>', verdict='head only', head=stats)]
        suite = dict(rows=rows, seconds=4, errors=dict(base=['<script>bad'], head=[]))
        self.write('benchmark-results/comparison.json',
                   dict(labels=dict(base='abc', head='def'), rounds=1, platform='Linux',
                        cpus=4, php='8.4', suites=dict(micro=suite)))
        for side, samples in [('base', {'stock': [10, 12]}),
                              ('head', {'stock': [20, 30], '<new>': [31]})]:
            self.write(f'benchmark-results/{side}.json', dict(samples_ns=dict(micro=samples)))
        page = render('benchmarks', self.root, 'success')
        for value in ('+100.0%', '±5.0%', 'Runner drift', 'head only', '&lt;new&gt;',
                      '&lt;script&gt;bad', '20.0 / 30.0', '31', 'width:50.00%'):
            self.assertIn(value, page)
        self.assertNotIn('<script>bad', page)

    def census(self, rows, tested, matches, status='ok'):
        def ratio(total):
            return dict(matches=matches, total=total, percent=100 * matches / total if total else None)

        self.write('compatibility-php-census/census.json', dict(
            version='8.4.29', sdk='phpc-8.4.29-linux-aarch64-v2', profile='sdk-full',
            compiler_revision='a' * 40, commit='b' * 40, phpc_sha256='c' * 64, sdk_fingerprint='d' * 64,
            results=rows, counts=dict(unmeasured=21720 - len(rows)), status=status,
            selections=sorted({row['selection'] for row in rows}),
            verified_coverage=ratio(21720), tested_agreement=ratio(tested)))

    def test_release_census_and_offline_totals_are_separate(self):
        rows = [dict(test=f'case-{i}.phpt', selection='upstream', outcome='pass',
                     run='PASS', vm='PASS', embedded='PASS', unexpected=False) for i in range(332)]
        for i in range(14):
            rows.append(dict(test=f'other-{i}.phpt', selection='other',
                             outcome='expectation_only' if i < 8 else 'harness_error',
                             run='PASS', vm='FAIL', embedded='FAIL', unexpected=False))
        self.census(rows, 340, 332)
        self.write('compatibility-php-8.4/gate.json',
                   dict(status='ok', suites=dict(local=dict(regressions=[])), checks={}))
        self.write('compatibility-php-8.4/local.json', dict(summary={'PASS': 156},
                   results=[dict(test=f'local-{i}.phpt', status='PASS') for i in range(156)]))
        page = render('compatibility', self.root, 'success')
        census, offline = page.split('Offline checks · local suite executions')
        for label in ('332 / 21,720', '1.529%', '332 / 340', '97.647%', '346 distinct reviewed',
                      '21,374 unmeasured', 'Exceptions and regressions (14)', 'other-13.phpt',
                      'other</td><td>14</td><td>0</td><td>8</td><td>6</td><td>0',
                      'phpc-8.4.29-linux-aarch64-v2', 'a' * 40, 'b' * 40):
            self.assertIn(label, census)
        self.assertNotIn('case-0.phpt', census)
        self.assertNotIn('156 / 156', census)
        self.assertIn('156 / 156', offline)
        self.assertLess(len(page.encode()), 1_000_000)

    def test_census_escapes_results_and_omits_raw_diagnostics(self):
        row = dict(test='Zend/<tag>.phpt', selection='<group>', outcome='harness_error',
                   run='PASS', vm='FAIL', embedded=None, unexpected=True,
                   reason='failed in /private/worktree')
        self.census([row], 0, 0, status='regression')
        page = render('compatibility', self.root, 'failure')
        for label in ('&lt;group&gt;', 'Zend/&lt;tag&gt;.phpt', '0 / 21,720', 'no completed comparisons',
                      'harness error', 'PASS</td><td>FAIL</td><td>—', 'class="warn">Unexpected'):
            self.assertIn(label, page)
        for label in ('<tag>', '<group>', '/private', '0 / 0'):
            self.assertNotIn(label, page)

    def test_census_duplicate_path_cannot_raise_coverage(self):
        row = dict(test='shared.phpt', selection='upstream', outcome='pass',
                   run='PASS', vm='PASS', embedded='PASS', unexpected=False)
        self.census([row, dict(row, selection='stdlib')], 2, 2)
        page = render('compatibility', self.root, 'success')
        self.assertIn('Inconsistent path totals', page)
        self.assertNotIn('2 / 21,720', page)

    def test_census_missing_execution_cannot_count_as_tested(self):
        row = dict(test='incomplete.phpt', selection='upstream', outcome='harness_error',
                   run='PASS', vm='FAIL', embedded=None, unexpected=False)
        self.census([row], 1, 0)
        page = render('compatibility', self.root, 'success')
        self.assertIn('Inconsistent path totals', page)
        self.assertNotIn('0 / 1', page)

    def test_controls_and_missing_cases(self):
        folder = 'compatibility-php-8.3/'
        self.write(folder + 'gate.json', dict(status='regression', checks=dict(extensions='ok'),
                   suites=dict(controls=dict(regressions=[]),
                               moved=dict(regressions=[dict(kind='dropped', test='missing.phpt')]))))
        self.write(folder + 'controls.json', dict(summary={'FAIL': 1},
                   results=[dict(test='wrong.phpt', status='FAIL', reason='</pre><script>')]))
        page = render('compatibility', self.root, 'failure')
        self.assertIn('data-result="ok"><td><details><summary>controls', page)
        self.assertIn('FAIL · wrong.phpt', page)
        self.assertIn('missing.phpt', page)
        self.assertIn('incomplete data</td><td>—', page)
        self.assertIn('data-result="regression"', page)
        self.assertNotIn('</pre><script>', page)
        self.assertIn('8.4 · missing gate report', page)

    def test_runtime_evidence_and_detailed_verdict(self):
        folder = 'compatibility-php-8.4/'
        self.write(folder + 'gate.json', dict(status='regression', checks={},
                   suites=dict(relocatable=dict(regressions=[]))))
        self.write(folder + 'relocatable.json', dict(summary={'FAIL': 1}, baseline='host',
                   runtime={'libraries': {'pcre': '10.49'}}, compiler_revision='a' * 40,
                   verdicts={'EXPECTATION_MATCH': 1},
                   results=[dict(test='warning.phpt', status='FAIL', verdict='EXPECTATION_MATCH')]))
        page = render('compatibility', self.root, 'success')
        for label in ('10.49', 'a' * 40, 'Verdict totals', 'EXPECTATION_MATCH · warning.phpt', 'Raw fail'):
            self.assertIn(label, page)

    def test_summary_and_parity(self):
        for minor, hooks in [('8.3', 'SKIP'), ('8.4', 'PASS')]:
            folder = f'compatibility-php-{minor}/'
            self.write(folder + 'gate.json', dict(status='ok', checks={'stdlib-controls': 'ok'},
                       suites=dict(local=dict(regressions=[]), moved=dict(regressions=[]))))
            for suite in ('local', 'moved'):
                self.write(folder + suite + '.json', dict(summary={'PASS': 2} if hooks == 'PASS' else {'PASS': 1, 'SKIP': 1},
                           results=[dict(test='<hooks>.phpt', status=hooks), dict(test='ok.phpt', status='PASS')]))
            self.write(folder + 'stdlib-controls.json', dict(summary={'FAIL': 1},
                       results=[dict(test='control.phpt', status='FAIL')]))
        page = render('compatibility', self.root, 'success')
        summary, details = page.split('<h2>PHP 8.3')
        self.assertIn('<td>8.3</td><td>ok</td><td>0</td><td>2 / 2</td><td>2</td><td>1</td><td>0</td>', summary)
        self.assertIn('<td>8.4</td><td>ok</td><td>0</td><td>4 / 4</td><td>0</td><td>1</td><td>0</td>', summary)
        self.assertIn('&lt;hooks&gt;.phpt</td><td>local</td><td>SKIP</td><td>PASS</td>', summary)
        self.assertNotIn('control.phpt', summary)
        self.assertIn('control.phpt', details)

    def test_unexpected_outcomes(self):
        folder = 'compatibility-php-8.3/'
        problems = [dict(test=name) for name in ('skip', 'unsupported', 'dropped')]
        self.write(folder + 'gate.json', dict(status='regression', checks={'applications': 'regression'},
                   suites=dict(local=dict(regressions=problems), controls=dict(regressions=[dict(test='bad')]))))
        self.write(folder + 'local.json', dict(summary={'SKIP': 1, 'UNSUPPORTED': 1},
                   results=[dict(test='skip', status='SKIP'), dict(test='unsupported', status='UNSUPPORTED')]))
        self.write(folder + 'controls.json', dict(summary={'FAIL': 2},
                   results=[dict(test='bad', status='FAIL'), dict(test='good', status='FAIL')]))
        page = render('compatibility', self.root, 'failure')
        self.assertIn('regression</td><td>5</td><td>0 / 2</td><td>0</td><td>1</td><td>1</td>', page)
        self.assertIn('missing gate report</td><td>—', page)

    def test_incomplete_runs(self):
        self.assertIn('unavailable', render('benchmarks', self.root, 'failure'))
        self.write('compatibility-php-8.4/gate.json',
                   dict(status='error', error='PHP missing', suites={}, checks={}))
        page = render('compatibility', self.root, 'failure')
        self.assertIn('PHP missing', page)
        self.assertIn('Census unavailable', page)
        self.assertNotIn('Verified coverage', page)


if __name__ == '__main__':
    unittest.main()
