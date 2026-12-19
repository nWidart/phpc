#!/bin/sh
# Exercise the generated repository and Composer's real file downloader offline.
set -eu
repo=$(cd "$(dirname "$0")/.." && pwd)
sha=${GITHUB_SHA:-$(git -C "$repo" rev-parse HEAD)}
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
export COMPOSER_HOME="$work/composer-home" COMPOSER_DISABLE_NETWORK=1
export XDG_CACHE_HOME="$work/cache"
cd "$work"
printf '%s\n' '{"name":"example/app","version":"1.0.0","repositories":[{"packagist.org":false}]}' > composer.json
composer config repositories.phpc composer "file://$repo/website/dist/composer"
composer require --dev --no-plugins --no-scripts --no-install 'nwidart/phpc:^0.1.0'

# Check the URL written to the lock before redirecting the download to a
# file mirror. Composer still verifies the original distribution checksum.
git -C "$repo" show "$sha:packages/composer/bin/phpc" > phpc
origin=$(git -C "$repo" remote get-url origin)
node --input-type=module - "$sha" "$origin" <<'JS'
import { readFileSync, writeFileSync } from 'node:fs';
import { pathToFileURL } from 'node:url';
const lock = JSON.parse(readFileSync('composer.lock', 'utf8'));
const dist = lock['packages-dev'][0].dist;
const sha = process.argv[2];
const repo = process.env.GITHUB_REPOSITORY ?? process.argv[3].split(/github\.com[:/]/)[1].replace(/\.git$/, '');
const url = `https://raw.githubusercontent.com/${repo}/${sha}/packages/composer/bin/phpc`;
if (dist.url !== url || dist.reference !== sha || !/^[0-9a-f]{40}$/.test(dist.shasum)) {
  throw new Error('Expected the commit-pinned Composer launcher and checksum');
}
dist.url = pathToFileURL('phpc').href;
writeFileSync('composer.lock', JSON.stringify(lock));
JS
composer install --no-plugins --no-scripts
cmp phpc vendor/nwidart/phpc/phpc
if vendor/bin/phpc --version 2>error; then exit 1; fi
grep -F 'vendor/bin/phpc --install-sdk' error
test ! -e "$XDG_CACHE_HOME/phpc"
