"""Render existing CI results as standalone GitHub PR artifacts."""
from collections import Counter
from html import escape
import json
from pathlib import Path
import sys


def read(path):
    return json.loads(path.read_text())


def table(columns, rows):
    headers = ''.join(f'<th>{name}</th>' for name in columns)
    return f'<div class="scroll"><table><thead><tr>{headers}</tr></thead><tbody>{"".join(rows)}</tbody></table></div>'


def details(label, data):
    return (f'<details><summary>{escape(label)}</summary>'
            f'<pre>{escape(json.dumps(data, indent=2, ensure_ascii=False))}</pre></details>')


def benchmark_row(row, samples):
    name = row['name']
    verdict = row['verdict']
    ratio = row.get('ratio')
    change = '—' if ratio is None else f'{ratio - 1:+.1%}'
    band = '—' if ratio is None else f'±{row["band"]:.1%}'
    cells = []
    peak = max(row[side]['p50'] for side in samples if side in row)
    for side in samples:
        if side not in row:
            cells.append('<td>—</td>')
            continue
        stats = row[side]
        width = 100 * stats['p50'] / peak if peak else 0
        cells.append(f'<td>{stats["p50"]:,.1f} / {stats["p95"]:,.1f}'
                     f'<i style="width:{width:.2f}%"></i></td>')
    return (f'<tr data-result="{escape(verdict)}"><td>{details(name, samples)}</td>'
            f'{"".join(cells)}<td>{change}</td><td>{band}</td><td>{escape(verdict)}</td></tr>')


def benchmarks(root):
    folder = root / 'benchmark-results'
    if not (folder / 'comparison.json').exists():
        return '<p>Comparison unavailable. See the compare job log.</p>'
    report = read(folder / 'comparison.json')
    samples = {side: read(folder / f'{side}.json')['samples_ns'] for side in ('base', 'head')}
    labels = report['labels']
    parts = [f'<p>Base {escape(labels["base"])} → merge {escape(labels["head"])} · '
             f'{report["rounds"]:d} alternating rounds · {escape(report["platform"])} · '
             f'{report["cpus"]:d} CPUs · {escape(report["php"])}</p>',
             '<p>Times and expanded samples in ns. Lower is better. Bars compare medians within each row. '
             'Cold and checkout measure launches, warm microbenchmarks measure batches and Laravel measures requests.</p>']
    for suite, data in report['suites'].items():
        counts = Counter(row['verdict'] for row in data['rows'])
        summary = ' · '.join(f'{n} {escape(k)}' for k, n in counts.items()) or 'No rows'
        parts.append(f'<h2>{escape(suite)} · {data["seconds"]:.1f} s</h2><p>{summary}</p>')
        for side, errors in data['errors'].items():
            parts.extend(f'<p class="warn">{escape(side)} · {escape(error)}</p>' for error in errors)
        if any('stock' in row['name'] and row['verdict'] in ('faster', 'slower') for row in data['rows']):
            parts.append('<p class="warn">Stock PHP moved outside the noise band. Runner drift may affect this suite.</p>')
        rows = []
        for row in sorted(data['rows'], key=lambda r: r.get('ratio', 0), reverse=True):
            values = {side: suites[suite].get(row['name'], []) for side, suites in samples.items()}
            rows.append(benchmark_row(row, values))
        parts.append(table(['Case', 'Base p50 / p95', 'Merge p50 / p95', 'Change', 'Noise', 'Result'], rows))
    return ''.join(parts)


CONTROL_SUITES = {'controls', 'stdlib-controls'}
PHPT_CHECKS = {'stdlib', 'stdlib-moved', 'stdlib-controls', 'extension-cases'}


def compatibility_summary(version, status, totals):
    values = [totals['regressions'], f"{totals['passed']} / {totals['applicable']}",
              totals['skips'], totals['controls'], totals['unsupported']]
    if status not in ('ok', 'regression') or totals['missing']:
        values = ['—'] * len(values)
        if totals['missing']:
            status += ' · incomplete data'
    warning = ' class="warn"' if status != 'ok' else ''
    cells = ''.join(f'<td>{value}</td>' for value in values)
    return f'<tr><td>{escape(version)}</td><td{warning}>{escape(status)}</td>{cells}</tr>'


def count_cases(totals, suite, cases, problems, verdict):
    unexpected = {problem['test'] for problem in problems}
    for case in cases:
        status = case['status']
        # Helper checks only expose a suite verdict. A failed helper cannot confirm individual skips or controls.
        accepted = case['test'] not in unexpected and (verdict == 'ok' or bool(problems))
        totals['unsupported'] += status == 'UNSUPPORTED'
        if suite in CONTROL_SUITES:
            totals['controls'] += accepted and status == 'FAIL'
        elif accepted and status == 'SKIP':
            totals['skips'] += 1
        else:
            totals['applicable'] += 1
            totals['passed'] += status == 'PASS'


def parity_table(matrix):
    if not matrix:
        return ''
    rows = []
    for (test, suite), results in sorted(matrix.items()):
        cells = ''.join(f'<td>{escape(results.get(minor, "—"))}</td>' for minor in ('8.3', '8.4'))
        rows.append(f'<tr><td>{escape(test)}</td><td>{escape(suite)}</td>{cells}</tr>')
    return ('<details><summary>Parity by test and suite</summary>'
            '<p>Raw PHPT results for recorded cases, excluding intentional failures. '
            'A dash means no result was recorded. See the gates below for unexpected outcomes.</p>'
            + table(['Test', 'Suite', 'PHP 8.3', 'PHP 8.4'], rows) + '</details>')


def census_ratio(ratio):
    matches, total = ratio['matches'], ratio['total']
    if not total:
        return '— (no completed comparisons)'
    return f'<strong>{matches:,d} / {total:,d}</strong> ({100 * matches / total:.3f}%)'


def targeted(root, revision):
    heading = '<h2>Targeted upstream checks · partial sample</h2>'
    path = root / 'compatibility-php-targeted/targeted.json'
    try:
        data = read(path)
        if data['schema'] != 1 or data['kind'] != 'targeted' or data['revision'] != revision:
            raise ValueError('wrong report or merge revision')
        return heading + targeted_summary(data)
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        return heading + '<p class="warn">Targeted results unavailable for this merge. See the targeted job log.</p>'


def targeted_summary(data):
    counts, timing, rows = data['counts'], data['timing'], data['results']
    status = data['status']
    selected = counts['selected']
    reported = len(rows)
    outcomes = Counter(row['outcome'] for row in rows)
    unexpected = sum(row['unexpected'] for row in rows)
    if (status not in ('ok', 'regression', 'error') or reported != counts['reported']
            or reported != len({row['test'] for row in rows}) or reported > selected
            or unexpected != counts['unexpected'] or outcomes != data['outcomes']
            or status != 'error' and (not reported or selected != reported
                                      or bool(unexpected) != (status == 'regression'))):
        raise ValueError('inconsistent targeted totals')
    goal = {True: 'met', False: 'missed', None: 'unavailable'}[timing['within_goal']]
    parts = [f'<p>Gate <strong>{escape(status)}</strong> · {reported:,d} of {selected:,d} cases reported · '
             f'{unexpected:,d} unexpected · {selected - reported:,d} unavailable</p>',
             f'<p>Job time {timing["seconds"]:.1f} s · {timing["goal_seconds"]:d} s goal {goal}. '
             'Includes setup and build. Excludes queue time and artifact upload.</p>']
    if status == 'error':
        parts.append(f'<p class="warn">Incomplete check. {escape(data["reason"])}. See the job log.</p>')
    if reported:
        modes = []
        for mode in ('run', 'vm', 'embedded'):
            planned = sum(item['planned'][mode] for item in data['selected'])
            flags = data['modes'][mode]
            executed = data['executed'][mode]
            if (any(flags[s] != sum(row[mode] == s for row in rows) for s in ('PASS', 'FAIL'))
                    or not flags['PASS'] <= executed <= flags['PASS'] + flags['FAIL'] <= planned):
                raise ValueError('inconsistent targeted mode counts')
            modes.append(f'<tr><td>{mode}</td><td>{planned:,d}</td><td>{executed:,d}</td>'
                         f'<td>{flags["PASS"]:,d}</td><td>{flags["FAIL"]:,d}</td></tr>')
        parts.append(table(['Mode', 'Planned', 'Confirmed executions', 'Strict passes', 'Failure flags'], modes))
        parts.append('<p>Pack and link rejections can flag failure before execution. '
                     'Outcomes cover only the requested modes.</p>')
        parts.append('<p>' + ' · '.join(f'{escape(key.replace("_", " "))} {value:,d}'
                                        for key, value in sorted(outcomes.items())) + '</p>')
        for row in rows:
            if row['unexpected']:
                parts.append(f'<p class="warn">{escape(row["test"])} · {escape(row["outcome"])}</p>')
    selections = []
    for group in ('selected', 'skipped'):
        for item in data[group]:
            planned = item.get('planned', {})
            cells = ''.join(f'<td>{planned.get(mode, 0):,d}</td>' for mode in ('run', 'vm', 'embedded'))
            selections.append(f'<tr><td>{escape(item["selection"])}</td><td>{group}</td>'
                              f'<td>{escape(item["reason"])}</td>{cells}<td>{item["excluded"]:,d}</td></tr>')
    if selections:
        parts.append(table(['Selection', 'Decision', 'Reason', 'Run', 'VM', 'Embedded', 'Excluded'], selections))
        parts.append('<p>Mode plans count each path once. Exclusions count unsampled paths per manifest.</p>')
    return ''.join(parts)


def compatibility_scope(root):
    path = root / 'compatibility-php-scope/scope.json'
    if not path.is_file():
        if (root / 'compatibility-php-targeted/targeted.json').is_file():
            return '<p class="warn">Targeted results unavailable. Missing merge scope.</p>'
        return census(root)
    scope = read(path)
    summary = ('<h2>Pull request checks</h2>'
               f'<p>Tested merge revision <code>{escape(scope["revision"])}</code>. '
               'The offline matrix checks PHP 8.3 and 8.4. Separate controls check the census and reporting rules.</p>')
    if scope["full"]:
        summary += '<p>Targeted sample skipped for the requested full census.</p>'
        summary += census(root)
    else:
        if scope.get("targeted"):
            summary += targeted(root, scope["revision"])
        summary += ('<p>Full census skipped for this PR. Apply the <code>full-census</code> label '
                    'to run every registered selection.</p>')
    summary += '<h2>Latest verified nightly census on main</h2>'
    base = scope["baseline"]
    if not base:
        return summary + '<p>No verified main result available. No coverage inferred from PR checks.</p>'
    return (summary + f'<p>PHP {escape(base["version"])} · {escape(base["date"])} · '
            f'<code>{escape(base["revision"])}</code> · run {base["run"]:d}</p>'
            f'<p>{census_ratio(base)} strict matches across the upstream inventory. '
            f'{base["paths"]:,d} distinct reviewed paths. This historical score excludes PR results.</p>')


def census(root):
    path = root / 'compatibility-php-census/census.json'
    heading = '<h2>Upstream PHP release census</h2>'
    data = read(path) if path.is_file() else {}
    cases = data.get('results', [])
    if data.get('status') not in ('ok', 'regression') or not cases:
        return heading + '<p class="warn">Census unavailable. See the census job log.</p>'
    # The producer assigns shared paths to one selection. Never count them again.
    groups = {name: Counter() for name in data['selections']}
    differences = []
    for case in cases:
        counts = groups[case['selection']]
        counts['paths'] += 1
        counts[case['outcome']] += 1
        counts['unexpected'] += case['unexpected']
        if case['outcome'] != 'pass' or case['unexpected']:
            gate = '<td class="warn">Unexpected</td>' if case['unexpected'] else '<td>Known</td>'
            modes = ''.join(f'<td>{escape(case[key] or "—")}</td>' for key in ('run', 'vm', 'embedded'))
            differences.append(f'<tr><td>{escape(case["test"])}</td><td>{escape(case["selection"])}</td>'
                               f'<td>{escape(case["outcome"].replace("_", " "))}</td>{modes}{gate}</tr>')

    coverage, agreement = data['verified_coverage'], data['tested_agreement']
    passed = sum(c['pass'] for c in groups.values())
    tested = passed + sum(c['expectation_only'] + c['comparison_failure'] for c in groups.values())
    if (len({case['test'] for case in cases}) != len(cases)
            or len(cases) + data['counts']['unmeasured'] != coverage['total']
            or passed != coverage['matches'] or passed != agreement['matches'] or tested != agreement['total']):
        return heading + '<p class="warn">Census unavailable. Inconsistent path totals.</p>'
    parts = [heading,
             f'<p>PHP {escape(data["version"])} · {escape(data["sdk"])} · '
             f'gate <strong>{escape(data["status"])}</strong></p>',
             f'<p>Verified coverage of all upstream PHPTs · {census_ratio(coverage)}<br>'
             f'Agreement on fully tested paths · {census_ratio(agreement)}</p>',
             f'<p>{len(cases):,} distinct reviewed paths · {data["counts"]["unmeasured"]:,d} unmeasured. '
             'A strict match requires the stock result in run, VM and embedded modes. '
             'The reviewed sample alone cannot establish compatibility across all PHP features.</p>']
    rows = []
    for name, counts in groups.items():
        other = counts['expectation_only'] + counts['comparison_failure']
        incomplete = counts['paths'] - counts['pass'] - other - counts['xfail'] - counts['diagnostic_only']
        rows.append(f'<tr><td>{escape(name)}</td><td>{counts["paths"]}</td><td>{counts["pass"]}</td>'
                    f'<td>{other}</td><td>{counts["xfail"]}</td><td>{counts["diagnostic_only"]}</td>'
                    f'<td>{incomplete}</td><td>{counts["unexpected"]}</td></tr>')
    parts.append(table(['Selection', 'Distinct paths', 'Strict matches', 'Output or exit differences',
                        'Upstream XFAIL', 'Unseeded diagnostic', 'Incomplete', 'Unexpected'], rows))
    parts.append('<p>Each path counts once. Differences, upstream XFAILs, unseeded diagnostics and '
                 'incomplete runs receive no coverage credit. Agreement excludes upstream XFAILs, '
                 'unseeded diagnostics and incomplete runs.</p>')
    if differences:
        parts.append(f'<details><summary>Exceptions and regressions ({len(differences)})</summary>'
                     + table(['Path', 'Selection', 'Outcome', 'Run', 'VM', 'Embedded', 'Gate'], differences)
                     + '</details>')
    parts.append(details('Compiler revision, PHP source and SDK', {
        key: data[key] for key in ('compiler_revision', 'phpc_sha256', 'commit', 'profile', 'sdk_fingerprint')
    }))
    return ''.join(parts)


def compatibility(root):
    parts = []
    summaries = []
    matrix = {}
    for minor in ('8.3', '8.4'):
        folder = root / f'compatibility-php-{minor}'
        if not (folder / 'gate.json').exists():
            summaries.append(compatibility_summary(minor, 'missing gate report', Counter()))
            parts.append(f'<h2>PHP {minor} · missing gate report</h2>')
            continue
        gate = read(folder / 'gate.json')
        version = gate.get('environment', {}).get('version', minor)
        parts.append(f'<h2>PHP {escape(version)} · {escape(gate["status"])}</h2>')
        if 'error' in gate:
            parts.append(f'<p class="warn">{escape(gate["error"])}</p>')
        rows = []
        totals = Counter()
        for suite, result in {**gate['suites'], **gate['checks']}.items():
            problems = result['regressions'] if isinstance(result, dict) else []
            verdict = result if isinstance(result, str) else ('regression' if problems else 'ok')
            totals['regressions'] += len(problems) if isinstance(result, dict) else int(verdict == 'regression')
            label = escape(suite)
            counts = ['—'] * 4
            path = folder / f'{suite}.json'
            if path.exists():
                raw = read(path)
                counts = [int(raw['summary'].get(k, 0)) for k in ('PASS', 'FAIL', 'SKIP', 'UNSUPPORTED')]
                if suite == 'relocatable' and 'runtime' in raw:
                    parts.append(details('Reference PHP and compiler', {
                        key: raw.get(key) for key in ('baseline', 'runtime', 'compiler_revision', 'phpc_sha256')
                    }))
                cases = sorted(raw['results'], key=lambda case: case['status'] == 'PASS')
                count_cases(totals, suite, cases, problems, verdict)
                if suite not in CONTROL_SUITES:
                    for case in cases:
                        matrix.setdefault((case['test'], suite), {})[minor] = case['status']
                body = details('Verdict totals', raw['verdicts']) if 'verdicts' in raw else ''
                body += ''.join(details(f'{c.get("verdict", c["status"])} · {c["test"]}', c) for c in cases)
                label = f'<details><summary>{label}</summary>{body}</details>'
            elif suite in gate['suites'] or suite in PHPT_CHECKS:
                totals['missing'] += 1
            if problems:
                label += details(f'{len(problems)} unexpected outcomes', problems)
            cells = ''.join(f'<td>{n}</td>' for n in counts)
            rows.append(f'<tr data-result="{escape(verdict)}"><td>{label}</td>{cells}<td>{escape(verdict)}</td></tr>')
        summaries.append(compatibility_summary(version, gate['status'], totals))
        parts.append(table(['Suite or check', 'Raw pass', 'Raw fail', 'Raw skip', 'Unsupported', 'Gate'], rows))
    summary = table(['PHP', 'Gate', 'Unexpected regressions', 'Passed / applicable', 'Expected skips',
                     'Intentional failures detected', 'Unsupported'], summaries)
    return (compatibility_scope(root) + '<h2>Offline checks · local suite executions</h2>' + summary
            + '<p>Each suite counts separately, so a fixture can count several times. '
            'These totals exclude controls and confirmed skips from passed / applicable. '
            'Regressions count unexpected cases and failed checks. '
            'Totals stay fixed when filtering the suite tables.</p>' + parity_table(matrix)
            + '<p>Expand a suite for verdicts and a test for execution details.</p>' + ''.join(parts))


def render(kind, root, status):
    title, build = {'benchmarks': ('Benchmark results', benchmarks),
                    'compatibility': ('PHP compatibility', compatibility)}[kind]
    template = Path(__file__).with_name('report.html').read_text()
    return template.replace('TITLE', title).replace('CONTENT', f'<p>{escape(status)}</p>' + build(root))


if __name__ == '__main__':
    print(render(sys.argv[1], Path(sys.argv[2]), sys.argv[3]))
