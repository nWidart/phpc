import records from './records.json';
import { z } from 'astro/zod';

export const groups = {
  native: 'Native compilation',
  json: 'JSON processing',
  laravel: 'Laravel',
  startup: 'Startup & memory',
  runtime: 'Runtime comparisons',
};
export const outcomes = {
  gain: 'Improvement',
  mixed: 'Mixed results',
  flat: 'No measurable gain',
  loss: 'Regression',
  baseline: 'Baseline',
};
export const repo = 'https://github.com/nWidart/phpc';
export const base = import.meta.env.BASE_URL.replace(/\/$/, '') + '/benchmarks/';
const schema = z.object({
  source: z.string(),
  published: z.iso.datetime({ offset: true }),
  measured: z.iso.date().optional(),
  commit: z.string().regex(/^[a-f0-9]{7,40}$/),
  group: z.enum(['native', 'json', 'laravel', 'startup', 'runtime']),
  outcome: z.enum(['gain', 'mixed', 'flat', 'loss', 'baseline']),
  metric: z.string(),
  rows: z.array(z.tuple([z.string(), z.number().positive()])).min(2),
  note: z.string(),
});

// Read the original reports at build time, including in shallow Pages checkouts.
const files = import.meta.glob('../../../benchmarks/**/*.md', {
  query: '?raw', import: 'default', eager: true,
}) as Record<string, string>;
const pending = new Map(Object.entries(files)
  .filter(([path, text]) => text.includes('**Result:**') && !path.endsWith('/go/pool.md'))
  .map(([path, text]) => [path.split('/benchmarks/')[1].slice(0, -3), text]));

export const reports = schema.array().parse(records).map(record => {
  const text = pending.get(record.source);
  if (!text) throw new Error('Missing or duplicate benchmark: ' + record.source);
  pending.delete(record.source);
  const slug = record.source.replace('/README', '').replaceAll('/', '-');
  const title = text.split('\n')[0].replace(/^# /, '');
  return { ...record, slug, title, text, historical: text.includes('**Status:** Historical'),
    url: base + 'reports/' + slug + '/' };
}).sort((a, b) => Date.parse(b.published) - Date.parse(a.published));
if (pending.size) throw new Error('Add benchmark records for ' + [...pending.keys()].join(', '));
export type Report = typeof reports[number];
export function report(slug: string) {
  const found = reports.find(r => r.slug === slug);
  if (!found) throw new Error('Unknown benchmark: ' + slug);
  return found;
}
export function dateLabel(iso: string) {
  return new Date(iso.slice(0, 10)).toLocaleDateString('en-GB', {dateStyle:'long', timeZone:'UTC'});
}
