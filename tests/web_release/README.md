# Check the first web page

Run from the phpc root with Python 3.10+, tar, network access and a temporary directory outside the checkout. Use trusted artifacts only. Checksums detect corruption. Review the [application code](journey.py), lockfiles and Laravel providers before running. The tests execute downloaded tools and build scripts.

## Test a published tag

Select a [release](https://github.com/nWidart/phpc/releases) containing the web SDK and both Docker starters. Run each check separately. A failure exits nonzero. Record the command, revision, target, archive digests, load, phase output and any manual intervention. Leave out credentials.

For the CLI use [the target's prerequisites](../../docs/web-sdk.md#choose-a-target), Composer 2, Node 24 and npm. Set `tag` including the leading v and `target` to the SDK triple.

```sh
downloads=$(mktemp -d)
gh release download "$tag" -R nWidart/phpc -D "$downloads" \
  -p "phpc-web-sdk-$tag-$target.tar.gz*"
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

The [Web SDK workflow](../../.github/workflows/web-sdk.yml) exercises the packaged CLI on each SDK target. On both native Linux runners the following command builds the image pair, generates local starters with that packaged CLI and substitutes the job's unique tags for the two local image names. Supply one Linux archive and checksum in `dist`.

```sh
python3 -B docker/smoke.py dist --first-page
```

The [release workflow](../../.github/workflows/release.yml) separately runs both Docker checks on amd64 against the actual digest-pinned starter archives before creating the GitHub release. This also requires the published images to be readable. No test publishes artifacts.

## What counts as working

Each fresh app uses the locked dependencies and a private state directory or volume. The Laravel skeleton keeps its original entry point, bootstrap, middleware and configuration. It uses a small Blade form, Vite bundle, disposable key and file sessions. The plain app autoloads a PSR interface. Both export with zero native functions.

- Fetch the page and its linked CSS and JavaScript. Check asset bodies and media types, a missing route, distinct CSRF tokens, a rejected cross-client POST, two successful multipart uploads, redirects and exact per-user JSON read back from session and disk.
- Preview again with a cache hit, edit the view, restart and verify the new page. Export, move the executable, remove sources, SDK and cache, clear PATH and check new and returning users.
- For each container path restart, build a visible change, replace the container, write more data and switch back to the saved image. Verify both generations of sessions and files on the same volume. Only disposable test projects and volumes are removed. Docker may retain build cache.
- Reject a missing Laravel key before readiness, check the diagnostic and confirm the original key still opens the sessions. See [recovery steps](../../docs/first-page.md#check-the-page).

See the [baseline](../../benchmarks/web/first-page.md) for timer boundaries and evidence limits. These are HTTP assertions. They do not execute JavaScript or measure browser rendering.
