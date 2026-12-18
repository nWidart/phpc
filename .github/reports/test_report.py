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

    def test_incomplete_runs(self):
        self.assertIn('unavailable', render('benchmarks', self.root, 'failure'))
        self.write('compatibility-php-8.4/gate.json',
                   dict(status='error', error='PHP missing', suites={}, checks={}))
        self.assertIn('PHP missing', render('compatibility', self.root, 'failure'))


if __name__ == '__main__':
    unittest.main()
