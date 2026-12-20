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

    def test_pr_scope_separates_historical_coverage_and_skipped_or_missing_census(self):
        scope = dict(revision="a" * 40, full=False, baseline=None)
        path = 'compatibility-php-scope/scope.json'
        self.write(path, scope)
        page = render('compatibility', self.root, 'success')
        self.assertIn('Full census skipped', page)
        self.assertIn('No verified main result', page)
        self.assertNotIn('Census unavailable', page)
        scope.update(full=True, baseline=dict(version='8.4.29', revision='b' * 40,
                     date='2026-12-19', matches=1129, paths=1208, total=21720, run=123))
        self.write(path, scope)
        page = render('compatibility', self.root, 'failure')
        current, history = page.split('Latest verified nightly census on main')
        self.assertIn('Census unavailable', current)
        self.assertNotIn('5.198%', current)
        for marker in ('5.198%', 'b' * 40, '2026-12-19', '1,208 distinct', 'run 123'):
            self.assertIn(marker, history)

    def targeted(self):
        self.write('compatibility-php-scope/scope.json',
                   dict(revision='a' * 40, full=False, targeted=True, baseline=None))
        return dict(schema=1, kind='targeted', revision='a' * 40, status='regression',
                    counts=dict(selected=1, reported=1, unexpected=1),
                    outcomes=dict(driver_failure=1), executed=dict(run=1, vm=0, embedded=0),
                    modes=dict(run=dict(PASS=1, FAIL=0), vm=dict(PASS=0, FAIL=1),
                               embedded=dict(PASS=0, FAIL=0)),
                    results=[dict(test='<unsafe>.phpt', selection='calls', outcome='driver_failure',
                                  unexpected=True, run='PASS', vm='FAIL', embedded=None, reason='/private')],
                    selected=[dict(selection='calls', reason='focused path', excluded=99,
                                   planned=dict(run=1, vm=1, embedded=0))],
                    skipped=[dict(selection='<new>', reason='awaiting registration', excluded=20)],
                    timing=dict(seconds=620.4, goal_seconds=600, within_goal=False))

    def test_targeted_is_separate_from_offline_and_census(self):
        data = self.targeted()
        self.write('compatibility-php-targeted/targeted.json', data)
        page = render('compatibility', self.root, 'failure')
        current, history = page.split('Latest verified nightly census on main')
        for label in ('partial sample', '1 unexpected', '620.4 s', '600 s goal missed',
                      'driver failure 1', 'focused path', 'awaiting registration', '&lt;new&gt;',
                      '&lt;unsafe&gt;.phpt', '<td>vm</td><td>1</td><td>0</td><td>0</td><td>1</td>'):
            self.assertIn(label, current)
        for label in ('/private', '<unsafe>', 'Verified coverage'):
            self.assertNotIn(label, page)
        self.assertNotIn('driver failure', history)
        self.write('compatibility-php-scope/scope.json',
                   dict(revision='a' * 40, full=True, targeted=False, baseline=None))
        full = render('compatibility', self.root, 'failure')
        self.assertIn('Targeted sample skipped', full)
        self.assertNotIn('driver failure', full)

    def test_targeted_missing_stale_inconsistent_or_failed(self):
        path = 'compatibility-php-targeted/targeted.json'
        data = self.targeted()
        self.assertIn('Targeted results unavailable', render('compatibility', self.root, 'failure'))
        for override in (dict(revision='b' * 40), dict(status='ok'), dict(results=[]),
                         dict(kind='census'), dict(executed=dict(run=2, vm=0, embedded=0))):
            self.write(path, {**data, **override})
            self.assertIn('Targeted results unavailable', render('compatibility', self.root, 'failure'))
        data.update(status='error', reason='driver <failed>', outcomes={}, results=[],
                    counts=dict(selected=1, reported=0, unexpected=0))
        data['timing']['within_goal'] = None
        self.write(path, data)
        page = render('compatibility', self.root, 'failure')
        for label in ('1 unavailable', 'goal unavailable', 'driver &lt;failed&gt;', 'focused path'):
            self.assertIn(label, page)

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
        # Distinct paths after assigning the eight shared cases to upstream.
        rows = []
        for name, passes, differences, incomplete in (
                ('upstream', 90, 0, 0), ('stdlib', 54, 2, 0), ('zend-calls', 89, 5, 6),
                ('standard-array', 99, 1, 0), ('standard-strings', 100, 0, 0),
                ('zend-objects', 74, 0, 26), ('date-values', 86, 0, 0),
                ('language-classes', 112, 1, 36), ('reflection-symbols', 102, 1, 0),
                ('spl-collections', 150, 0, 0), ('standard-math', 57, 0, 0),
                ('bcmath-values', 116, 0, 1), ('array-functions', 139, 0, 0),
                ('dom-modern', 145, 0, 0), ('json-filter', 149, 1, 0),
                ('object-serialization', 87, 0, 0), ('reflection-members', 121, 4, 0),
                ('regular-expressions', 136, 0, 0), ('simple-xml', 139, 0, 1),
                ('spl-interfaces', 120, 0, 0), ('string-functions', 153, 0, 0),
                ('unicode-text', 146, 0, 0), ('zend-enums', 123, 0, 21),
                ('zend-exceptions', 124, 0, 11), ('zend-generators', 152, 1, 3),
                ('zend-types', 145, 3, 0), ('array-transforms', 160, 0, 0),
                ('class-semantics', 119, 0, 29), ('date-arithmetic', 124, 0, 0),
                ('dom-nodes', 140, 0, 0), ('language-values', 128, 0, 12),
                ('lazy-objects', 142, 0, 0), ('property-hooks', 89, 0, 58),
                ('reflection-api', 136, 0, 0), ('spl-iterators', 142, 0, 0),
                ('sqlite-values', 74, 0, 0), ('string-formats', 148, 0, 0),
                ('trait-composition', 137, 0, 14), ('zend-dimensions', 123, 0, 22),
                ('zend-invocation', 99, 2, 47), ('zend-names', 113, 0, 32),
                ('zend-bugs-low', 159, 1, 0), ('zend-bugs-high', 144, 4, 12),
                ('array-extra', 160, 0, 0), ('strings-extra', 141, 1, 1),
                ('zend-gh-issues', 150, 3, 7), ('zend-direct-a-e', 127, 3, 30),
                ('zend-direct-f-z', 123, 3, 34), ('zend-type-declarations', 135, 0, 22),
                ('zend-features-a-m', 125, 11, 11), ('zend-features-n-z', 125, 0, 29),
                ('php-language', 155, 2, 0), ('standard-general', 96, 2, 0),
                ('standard-values', 157, 0, (1, 2)), ('date-extra', 131, 0, 1),
                ('spl-extra', 157, 3, 0), ('dom-extra', 160, 0, 0),
                ('mbstring-values', 143, 0, (3, 1)), ('core-extensions', 132, 0, (1, 5)),
                ('xml-family', 134, 0, (1, 3))):
            # A pair counts harness errors, then reviewed skips or unsupported cases.
            incomplete, unexecuted = incomplete if isinstance(incomplete, tuple) else (incomplete, 0)
            for outcome, count in (('pass', passes), ('expectation_only', differences),
                                   ('harness_error', incomplete), ('skip', unexecuted)):
                mode = 'PASS' if outcome == 'pass' else 'FAIL'
                modes = dict(run=None, vm=None, embedded=None) if outcome == 'skip' else dict(
                    run='PASS', vm=mode, embedded=mode)
                for i in range(count):
                    rows.append(dict(test=f'{name}-{outcome}-{i}.phpt', selection=name,
                                     outcome=outcome, unexpected=False, **modes))
        self.census(rows, 7590, 7536)
        for version, count in (('8.3', 156), ('8.4', 161)):
            self.write(f'compatibility-php-{version}/gate.json',
                       dict(status='ok', suites=dict(local=dict(regressions=[])), checks={}))
            self.write(f'compatibility-php-{version}/local.json', dict(summary={'PASS': count},
                       results=[dict(test=f'local-{i}.phpt', status='PASS') for i in range(count)]))
        page = render('compatibility', self.root, 'success')
        census, offline = page.split('Offline checks · local suite executions')
        for label in ('7,536 / 21,720', '34.696%', '7,536 / 7,590', '99.289%', '8,073 distinct reviewed',
                      '13,647 unmeasured', 'Exceptions and regressions (537)', 'bcmath-values-harness_error-0.phpt',
                      'core-extensions</td><td>138</td><td>132</td><td>0</td><td>0</td><td>0</td><td>6</td><td>0',
                      'zend-features-a-m</td><td>147</td><td>125</td><td>11</td><td>0</td><td>0</td><td>11</td><td>0',
                      'xml-family-skip-2.phpt', 'zend-direct-f-z-harness_error-33.phpt',
                      'stdlib</td><td>56</td><td>54</td><td>2</td><td>0</td><td>0</td><td>0</td><td>0',
                      'language-classes</td><td>149</td><td>112</td><td>1</td><td>0</td><td>0</td><td>36</td><td>0',
                      'zend-types</td><td>148</td><td>145</td><td>3</td><td>0</td><td>0</td><td>0</td><td>0',
                      'zend-invocation</td><td>148</td><td>99</td><td>2</td><td>0</td><td>0</td><td>47</td><td>0',
                      'zend-invocation-expectation_only-1.phpt', 'property-hooks-harness_error-57.phpt',
                      'zend-enums-harness_error-20.phpt', 'reflection-members-expectation_only-3.phpt',
                      'reflection-symbols</td><td>103</td><td>102</td><td>1</td><td>0</td><td>0</td><td>0</td><td>0',
                      'phpc-8.4.29-linux-aarch64-v2', 'a' * 40, 'b' * 40):
            self.assertIn(label, census)
        self.assertNotIn('upstream-pass-0.phpt', census)
        for label in ('156 / 156', '161 / 161'):
            self.assertNotIn(label, census)
            self.assertIn(label, offline)
        self.assertLess(len(page.encode()), 1_000_000)

    def test_census_separates_upstream_xfail_from_matches_and_incomplete_runs(self):
        rows = [dict(test='ext/spl/tests/gh10519.phpt', selection='spl', outcome='xfail',
                     unexpected=False, run='PASS', vm='PASS', embedded='PASS'),
                dict(test='ext/spl/tests/other.phpt', selection='spl', outcome='pass',
                     unexpected=False, run='PASS', vm='PASS', embedded='PASS')]
        self.census(rows, 1, 1)
        page = render('compatibility', self.root, 'success')
        for label in ('<th>Upstream XFAIL</th><th>Unseeded diagnostic</th><th>Incomplete</th>',
                      'spl</td><td>2</td><td>1</td><td>0</td><td>1</td><td>0</td><td>0</td><td>0',
                      'Exceptions and regressions (1)', 'gh10519.phpt</td><td>spl</td><td>xfail'):
            self.assertIn(label, page)

    def test_census_separates_unseeded_diagnostics_from_matches(self):
        rows = [dict(test='ext/random/tests/01_functions/bug46587.phpt', selection='random',
                     outcome='diagnostic_only', unexpected=False, run='FAIL', vm='FAIL', embedded='FAIL'),
                dict(test='ext/random/tests/other.phpt', selection='random', outcome='pass',
                     unexpected=False, run='PASS', vm='PASS', embedded='PASS')]
        self.census(rows, 1, 1)
        page = render('compatibility', self.root, 'success')
        for label in ('<th>Unseeded diagnostic</th><th>Incomplete</th>',
                      'random</td><td>2</td><td>1</td><td>0</td><td>0</td><td>1</td><td>0</td><td>0',
                      'Exceptions and regressions (1)', 'bug46587.phpt</td><td>random</td><td>diagnostic only'):
            self.assertIn(label, page)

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
