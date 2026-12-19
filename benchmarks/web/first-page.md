# First working web page

**Result:** From local archives to verified HTML, CSS and JavaScript, the packaged CLI took 4.2751 s for plain Composer and 25.2667 s for Laravel. Restarting unchanged previews took 0.3847 s and 0.9983 s. Both apps also passed Compose and plain Docker replacement and rollback. Budget for another compilation after a view edit.

**Setup:** 19 December 2026, Apple M3 Max, macOS arm64 and Linux arm64 containers. One observation per phase per app. [Web SDK run 50407518957](https://github.com/nWidart/phpc/actions/runs/50407518957) at `e5c3830`, local starter archives and [acceptance driver](../../tests/web_release/README.md) at `620e2d3` on `9bf972a`.

**Status:** Current. Experimental baseline. GitHub listed no phpc releases on the run date. These are CI packages and locally built images. Published downloads, anonymous registry access and amd64 were unverified locally.

## Raw observations

All times in seconds, lower is better. Each row used a fresh app, a private state directory or volume and two default workers. Install includes cold. The last column gives the host's 1, 5 and 15 minute load averages at the start of each case.

| Target and app | Install | Cold | Warm | Edit | Export | Rollback | Load |
|---|---:|---:|---:|---:|---:|---:|---|
| Compose · Composer | 3.7990 | 3.7903 | 0.1959 | 2.8938 | — | 0.3084 | 17.01 / 27.56 / 22.84 |
| Compose · Laravel | 17.2577 | 17.2490 | 0.4278 | 11.0476 | — | 0.4974 | 16.77 / 27.33 / 22.78 |
| Docker · Composer | 3.3082 | 3.2783 | 0.1501 | 2.7389 | — | 0.2436 | 15.35 / 25.97 / 22.44 |
| Docker · Laravel | 17.4467 | 17.4150 | 0.3807 | 10.9691 | — | 0.4817 | 14.99 / 25.54 / 22.33 |
| CLI · Composer | 4.2751 | 3.3183 | 0.3847 | 2.7472 | 2.1941 | — | 14.34 / 24.36 / 22.02 |
| CLI · Laravel | 25.2667 | 21.2675 | 0.9983 | 21.4502 | 17.5423 | — | 15.62 / 24.30 / 22.02 |

The rows ran in table order on a busy machine after development trials. No timed warmup or repeated sampling. A preliminary CLI export was finishing as the first case began. The longest observed phase was the Laravel CLI install. There are too few observations for percentiles or regression claims. Hardware allocation, network and cache behavior differ across targets. Do not rank deployment methods from these numbers.

For the Laravel CLI preview chart, the same observations in milliseconds are 21,267.5 cold, 998.3 warm and 21,450.2 after editing.

## Timing boundaries

Each monotonic timer ends after the expected page version, form, CSRF field and both linked asset responses pass over loopback HTTP. It excludes later session checks, browser rendering and JS execution. No health-check polling delay is included.

- **Install** starts with checksum verification of a local SDK or starter. It includes extraction, configuration, dependency installation, Vite where applicable, compilation and launch. Obtaining the fixtures, downloads, base images, toolchains and disposable keys is outside the timer.
- **Cold** starts at the first `phpc serve` after dependency and asset setup with an empty preview cache, or at the first container build with `--no-cache`, including in-image installs. Base layers and package manager caches can be warm. Compose uses separate build and `up -d --no-build --force-recreate` steps. Plain Docker uses build and run.
- **Warm** starts at another preview invocation after stopping the first one, or at container restart including stop. The CLI must report reuse.
- **Edit** starts before changing the PHP or Blade heading, including a unique comment to invalidate previous trials. Includes rebuilding and launching the changed app. Container paths include replacement. Preview was already stopped.
- **Export** starts at a separate web build and includes moving only the binary, deleting the app, cache and SDK, and starting with an empty PATH. **Rollback** starts at retagging the saved images and includes replacing the container with the original on the existing volume.

## What passed and what failed

The plain app autoloaded psr/container 2.0.2. Laravel used skeleton 13.11.0, framework 13.46.0, the repository's production lock, a small Blade view, file sessions, Vite 8.4.4 and laravel-vite-plugin 3.2.1. Both exports reported zero native functions. Both served a styled form, a 404, a rejected cross-client token (419), two multipart uploads, redirects (302) and JSON containing each user's own name and file. Original cookies worked after restarts, edits and relocation. Rollback preserved both the original and updated image's uploads and sessions.

All six recorded cases passed. Removing Laravel's key deliberately failed before readiness. Preview requested the existing APP_KEY and the container identified the key and state directory requirements. Restoring the original key retained both sessions. Laravel also reported its conditional maintenance include and a dynamic PDO driver. These fixtures need no database.

During setup, packaging rejected a PHP example in psr/log's README. The final plain fixture uses an autoloaded PSR interface that needs no packaging exception. A bare Location header after POST returned 303, so the fixture explicitly requests 302. A repeated edit hit a cached Docker layer, giving sub-second times for previously built content. The table excludes those trials and uses a unique edit per case.

## Reproduce

16-core M3 Max, 128 GiB, macOS 27.2.1, Python 3.15.3, packaged PHP 8.4.29 NTS, Composer 2.10.3, Node 26.15.1 and npm 11.21.3. Docker Desktop 4.102.0 with four CPUs and about 15 GiB, Engine 29.10.1, Compose 5.8.1, Debian 12.15 arm64, packaged PHP 8.4.29, Composer 2.11.3 and the starter's pinned Node 24 image. The Docker driver ran with only tar, Docker and its credential helpers on PATH.

Run from the driver revision with the [CLI and Docker prerequisites](https://nwidart.github.io/phpc/guides/quickstart/). The two original SDK archive SHA-256 values were `d5a63b9a13ed4679f0e1ce97699e8f62693e7af57b399476e0388ddf770c2068` (Mac) and `06f245ef9e88749db30f8d5f191f6ea3157d94baf0c3929b768d9f51834e77f0` (Linux). If the CI artifacts have expired, use the [packager](https://nwidart.github.io/phpc/guides/sdk/#reproduce-the-release-checks) at the tested SDK revision on each target and record new hashes.

```sh
set -eu
work=$(mktemp -d)
for target in aarch64-apple-darwin aarch64-unknown-linux-gnu; do
  gh run download 50407518957 -R nWidart/phpc -n "phpc-web-sdk-$target" -D "$work/$target"
done
mac="$work/aarch64-apple-darwin"
linux="$work/aarch64-unknown-linux-gnu"
pair=first-page-$(basename "$work" | tr '[:upper:]' '[:lower:]')
for stage in builder runtime; do
  docker build --provenance=false --target "$stage" -t "$pair:$stage" \
    -f docker/Dockerfile --build-arg VERSION=v0.1.0 "$linux"
done
python3 -B tests/web_release/local.py "$mac" "$pair:builder" "$pair:runtime" "$work/starters"
mkdir "$work/bin"
ln -s /usr/bin/tar /usr/local/bin/docker /usr/local/bin/docker-credential-* "$work/bin/"
python=$(command -v python3)
for mode in compose docker; do
  PATH="$work/bin" "$python" -Bu tests/web_release/check.py "$mode" "$work/starters"
done
python3 -Bu tests/web_release/check.py cli "$mac"
docker image rm "$pair:builder" "$pair:runtime"
```

Adjust the Docker Desktop tool paths as needed. Local generation changes only the two local image names to isolate the pair. The [release checks](../../tests/web_release/README.md) use the actual pinned archives. No sustained traffic, hardening, database migration or other framework is covered.
