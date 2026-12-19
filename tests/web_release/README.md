# Check the first web page

Run from the phpc root with Python 3.10+, tar, network access and a temporary directory outside the checkout. Use trusted artifacts only. Checksums detect corruption. Review the [application code](journey.py), lockfiles and Laravel providers before running. The tests execute downloaded tools and build scripts.

## Test a published tag

Select a [release](https://github.com/nWidart/phpc/releases) containing the phpc SDK and both Docker starters. Run each check separately. A failure exits nonzero. Record the command, revision, target, archive digests, load, phase output and any manual intervention. Leave out credentials.

For the CLI use [the target's prerequisites](https://nwidart.github.io/phpc/guides/sdk/#choose-a-target), Composer 2, Node 24 and npm. Set `tag` including the leading v and `target` to the SDK triple.

```sh
downloads=$(mktemp -d)
gh release download "$tag" -R nWidart/phpc -D "$downloads" \
  -p "phpc-sdk-$tag-$target.tar.gz*"
python3 -Bu tests/web_release/check.py cli "$downloads"
```

For Docker use Linux containers with BuildKit. Only the Compose check needs Compose. The test driver uses neither a host SDK nor PHP, Composer or Node. You can also download the archives and their .sha256 files manually into a new directory.

```sh
starters=$(mktemp -d)
gh release download "$tag" -R nWidart/phpc -D "$starters" -p 'phpc-docker-*.tar.gz*'
python3 -Bu tests/web_release/check.py compose "$starters"
python3 -Bu tests/web_release/check.py docker "$starters"
```

## Test before publication

The [phpc SDK workflow](../../.github/workflows/web-sdk.yml) exercises the packaged CLI on each SDK target. On both native Linux runners the following command builds the image pair, generates local starters with that packaged CLI and substitutes the job's unique tags for the two local image names. Supply one Linux archive and checksum in `dist`.

```sh
python3 -B docker/smoke.py dist --first-page
```

The [release workflow](../../.github/workflows/release.yml) separately runs both Docker checks on amd64 against the actual digest-pinned starter archives before creating the GitHub release. This also requires the published images to be readable. No test publishes artifacts.

## What counts as working

Each fresh app uses the locked dependencies and a private state directory or volume. The Laravel skeleton keeps its original entry point, bootstrap, middleware and configuration. It uses a small Blade form, Vite bundle, disposable key and file sessions. The plain app autoloads a PSR interface. Both export with zero native functions.

- Fetch the page and its linked CSS and JavaScript. Check asset bodies and media types, a missing route, distinct CSRF tokens, a rejected cross-client POST, two successful multipart uploads, redirects and exact per-user JSON read back from session and disk.
- Preview again with a cache hit, edit the view, restart and verify the new page. Export, move the executable, remove sources, SDK and cache, clear PATH and check new and returning users.
- For each container path restart, build a visible change, replace the container, write more data and switch back to the saved image. Verify both generations of sessions and files on the same volume. Only disposable test projects and volumes are removed. Docker may retain build cache.
- Reject a missing Laravel key before readiness, check the diagnostic and confirm the original key still opens the sessions. See [recovery steps](https://nwidart.github.io/phpc/guides/quickstart/#check-the-page).

See the [baseline](../../benchmarks/web/first-page.md) for timer boundaries and evidence limits. These are HTTP assertions. They do not execute JavaScript or measure browser rendering.

## Exercise the deployment image

Use a trusted [Linux SDK pair](https://nwidart.github.io/phpc/guides/docker-builds/#build-a-local-pair) from the revision under test, Docker with BuildKit and cgroup v2, and Python 3.10+ with assertions enabled. Network access is needed for base images, Nginx and the locked Composer dependency. Run from the checkout root.

```sh
python3 -Bu docker/smoke.py dist --operations
```

The [driver](operations.py) generates the Composer starter in the builder and replaces the inbox entry with [test-only PHP](operations.php). It runs the resulting executable as PID 1 on a read-only root with one CPU, 192 MiB memory, 32 processes, 32 MiB tmpfs, two workers, one queue slot and a private state volume. Each run creates a dedicated bridge and random loopback ports. Never deploy the fault routes or test credentials. Cleanup removes the test containers, volume, network and local app tags. Pulled dependencies and build cache can remain.

A passing run requires all of the following.

- A real Nginx hop supplies a public host, HTTPS scheme and client address. The same forged headers on a direct connection have no effect.
- Two login requests overlap on distinct workers. Check wrong credentials, rotated session IDs, SQLite sessions, cross-user CSRF rejection, separate multipart files, clean request state, logout and replay of the revoked cookie. Recheck persisted data on the other worker and after container restarts.
- Reject invalid framing and oversize input, time out a stalled upload, read a complete 4 MiB stream and disconnect during a backpressured 64 MiB response. Exhaust a PHP request's memory limit, kill a worker after a recorded write both before and after response headers, reject a truncated stream, and remove an in-flight temporary upload on deadline.
- Verify 503 on overflow and queue expiry without dispatch, 502 on worker death without replay, 504 on dispatch timeout, readiness loss and recovery, successful draining and forced cancellation before Docker's stop deadline.
- Send six batches of 80 requests with 256 KiB bodies through two clients. Read cgroup anonymous memory after each batch, require a spread below 32 MiB and zero OOM kills, and verify both original workers were replaced with `--max-requests 100`. The output includes all six samples. This is a bounded regression check. It cannot establish a leak-free lifetime or a safe capacity for another app.

On 2026-12-19 the check passed on Linux arm64 under Docker Desktop (Engine 29.10.1, Apple Silicon) with Debian 12 and embedded PHP 8.4.29 NTS. The local SDK used the verified PHP payload from the #105 build at `d76e1c3` with the compiler and server rebuilt from this change. The [phpc SDK jobs](../../.github/workflows/web-sdk.yml) build from source on both Linux architectures. Local coverage excludes amd64, real TLS, multiple hosts, kernel OOM termination and long soaks. The proxy fixture asserts HTTPS metadata over cleartext. Validate those deployment-specific paths and [shared storage and recovery](https://nwidart.github.io/phpc/guides/web-operations/) before rollout. Laravel's first-page checks remain separate.
