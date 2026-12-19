import { execFileSync, spawnSync } from 'node:child_process';
import { createHash } from 'node:crypto';
import { existsSync } from 'node:fs';

export function GET() {
  // Source archives have no commit to pin. Local clones may have a non-GitHub origin.
  if (!existsSync('../.git')) return Response.json({ packages: {} });
  const origin = spawnSync('git', ['remote', 'get-url', 'origin'], { encoding: 'utf8' }).stdout?.trim();
  const github = /^(?:https:\/\/|(?:ssh:\/\/)?git@)github\.com[:/]([\w.-]+\/[\w.-]+?)(?:\.git)?$/;
  const repo = process.env.GITHUB_REPOSITORY ?? origin?.match(github)?.[1];
  if (!repo) return Response.json({ packages: {} });

  const sha = execFileSync('git', ['rev-parse', 'HEAD'], { encoding: 'utf8' }).trim();
  if (process.env.GITHUB_SHA && process.env.GITHUB_SHA !== sha) throw new Error('Unexpected checkout revision');

  // Use exactly the Git blobs served at the pinned URL, even with local edits.
  const blob = (path: string) => execFileSync('git', ['show', `${sha}:${path}`]);
  const path = 'packages/composer/bin/phpc';
  const metadata = JSON.parse(blob('packages/composer/composer.json').toString());
  const version = '0.1.0';
  const pkg = {
    ...metadata,
    version,
    bin: ['phpc'], // Composer's file downloader uses the URL basename.
    dist: {
      type: 'file',
      url: `https://raw.githubusercontent.com/${repo}/${sha}/${path}`,
      reference: sha,
      shasum: createHash('sha1').update(blob(path)).digest('hex'),
    },
  };
  return Response.json({ packages: { [pkg.name]: { [version]: pkg } } });
}
