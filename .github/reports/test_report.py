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
        self.assertIn('PHP missing', render('compatibility', self.root, 'failure'))


if __name__ == '__main__':
    unittest.main()
