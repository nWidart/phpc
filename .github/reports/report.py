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


def compatibility(root):
    parts = ['<p>Linux gate verdicts include expected skips and intentional failures. '
             'Expand a suite for PHPT verdicts and a case for its execution modes.</p>']
    for minor in ('8.3', '8.4'):
        folder = root / f'compatibility-php-{minor}'
        if not (folder / 'gate.json').exists():
            parts.append(f'<h2>PHP {minor} · missing gate report</h2>')
            continue
        gate = read(folder / 'gate.json')
        version = gate.get('environment', {}).get('version', minor)
        parts.append(f'<h2>PHP {escape(version)} · {escape(gate["status"])}</h2>')
        if 'error' in gate:
            parts.append(f'<p class="warn">{escape(gate["error"])}</p>')
        rows = []
        for suite, result in {**gate['suites'], **gate['checks']}.items():
            problems = result['regressions'] if isinstance(result, dict) else []
            verdict = result if isinstance(result, str) else ('regression' if problems else 'ok')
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
                body = details('Verdict totals', raw['verdicts']) if 'verdicts' in raw else ''
                body += ''.join(details(f'{c.get("verdict", c["status"])} · {c["test"]}', c) for c in cases)
                label = f'<details><summary>{label}</summary>{body}</details>'
            if problems:
                label += details(f'{len(problems)} unexpected outcomes', problems)
            cells = ''.join(f'<td>{n}</td>' for n in counts)
            rows.append(f'<tr data-result="{escape(verdict)}"><td>{label}</td>{cells}<td>{escape(verdict)}</td></tr>')
        parts.append(table(['Suite or check', 'Raw pass', 'Raw fail', 'Raw skip', 'Unsupported', 'Gate'], rows))
    return ''.join(parts)


def render(kind, root, status):
    title, build = {'benchmarks': ('Benchmark results', benchmarks),
                    'compatibility': ('PHP compatibility', compatibility)}[kind]
    template = Path(__file__).with_name('report.html').read_text()
    return template.replace('TITLE', title).replace('CONTENT', f'<p>{escape(status)}</p>' + build(root))


if __name__ == '__main__':
    print(render(sys.argv[1], Path(sys.argv[2]), sys.argv[3]))
