# Build and run a web app with Docker

Use Docker with BuildKit and Linux containers. The experimental images target **linux/amd64** and **linux/arm64**. Use a native builder for the deployment platform. Docker runs Composer, PHP, phpc and the linker inside the builder. The app runs in a single container with a Rust listener and PHP workers.

## Pin both images

Choose a trusted [release](https://github.com/nWidart/phpc/releases) that includes `phpc-web-images.txt`. Save that file outside your app directory and keep it with your deployment configuration. Use the `builder=` and `runtime=` entries together. These are immutable multi-platform references for `ghcr.io/nwidart/phpc-builder` and `ghcr.io/nwidart/phpc-runtime`. The four architecture-specific lines identify the underlying images. Each version tag matches the [web SDK](web-sdk.md) from that release.

If no release lists the file yet, [build a local pair](#build-a-local-pair). Set `builder` and `runtime` to those local names and skip the following assignments.

```sh
builder=$(sed -n 's/^builder=//p' ../phpc-web-images.txt)
runtime=$(sed -n 's/^runtime=//p' ../phpc-web-images.txt)
test -n "$builder" && test -n "$runtime"
```

## Compile a page

Start in an empty directory. Create `public/index.php` and the following `Dockerfile`.

```sh
mkdir public
printf '%s\n' '<?php echo "Hello from PHP";' > public/index.php
```

```dockerfile
ARG BUILDER=scratch
ARG RUNTIME=scratch
FROM ${BUILDER} AS build
COPY public/ public/
RUN --network=none phpc build --web -o /site

FROM ${RUNTIME}
COPY --from=build --chmod=0555 /site /app/site
```

```sh
docker build --build-arg BUILDER="$builder" --build-arg RUNTIME="$runtime" -t my-site:trial .
```

The builder starts in `/build` with the SDK installed at `/opt/phpc`. Both images use Debian 12 and glibc. The runtime includes CA roots, the [full profile's shared libraries](web-sdk.md#deploy-and-upgrade) and SDK notices. Check your own application and dependency licenses before distributing it. Inspect the linked libraries with `docker run --rm --entrypoint ldd my-site:trial /app/site`.

For a Composer application, copy the manifests, lockfile and required source directories into the build stage. Run `composer install --no-dev --no-plugins --no-scripts --optimize-autoloader` there before compiling. Review any scripts or plugins you need to enable. For Laravel, follow the [audit and trusted build steps](laravel-web.md#build-and-run), copy built Vite assets from a separate frontend build and use `phpc build --web --trust-laravel -o /site`. Keep the full profile unless you have checked all [required extensions](web-sdk.md#check-extension-requirements).

Exclude secrets, local dependencies, caches, data and Git metadata from the build context with `.dockerignore`. Use BuildKit secret mounts for private downloads and keep production credentials out of build arguments and layers. Treat build caches as sensitive. Compiled strings, templates and public assets can still disclose values. Only copy the executable into the runtime.

## Run on a read-only filesystem

```sh
docker run -d --name my-site --read-only --tmpfs /tmp:mode=1777,size=64m \
  --mount type=volume,source=my-site-state,target=/var/lib/phpc \
  --cap-drop=ALL --security-opt=no-new-privileges --stop-timeout=10 \
  -p 127.0.0.1:8000:8080 my-site:trial
docker logs my-site
docker exec my-site /app/site healthcheck
```

Wait for `Listening on http://0.0.0.0:8080` and a successful probe. Open [the page](http://127.0.0.1:8000/) and expect `Hello from PHP`. The image's health check runs the same command. It probes worker readiness through a private socket. Also test a real URL to check application dependencies.

- The executable runs directly as PID 1 with UID and GID 10001. A fresh Docker volume inherits ownership and mode 0700 from `/var/lib/phpc`. Allow Docker's normal volume initialization. For bind mounts, existing volumes or a custom `PHPC_STATE_DIR`, provision a private writable directory with that owner and mode at the chosen absolute path. Keep each app and environment separate.
- Defaults are `PHPC_HOST=0.0.0.0`, `PORT=8080`, `PHPC_STATE_DIR=/var/lib/phpc` and two workers. For a different port and concurrency use `-e PORT=9000 -e PHPC_WORKERS=4 -p 127.0.0.1:8000:9000` in place of the port mapping. Set address and port through the environment so the health check inherits them. Binding to loopback inside the container prevents access through the published port.
- Supply [Laravel state and configuration](laravel-web.md#runtime-state), including a stable external `APP_KEY`, at runtime. Terminate TLS separately. Set the stop timeout above the [drain timeout](web.md#run-the-executable).
- Use `docker stop my-site` to send SIGTERM and `docker rm my-site` to remove the stopped container. Reuse the volume on replacement. Back up state before upgrades.

To update, take **both** references from the new release, rebuild dependencies and the executable, then smoke-test the new application image against disposable state. Deploy that tested app by digest. Keep the previous pair and application digest for rollback and check data compatibility before switching back.

## Build a local pair

From a phpc checkout matching the SDK, unpack the trusted [Web SDK artifact](web-sdk.md#download-and-verify) for your Linux architecture into `dist/`. Leave the inner archive and its checksum intact. Use a directory containing just those two files.

```sh
version=v$(sed -n 's/^version = "\(.*\)"/\1/p' Cargo.toml | head -1)
builder=phpc-builder:local
runtime=phpc-runtime:local
docker build -f docker/Dockerfile --target builder --build-arg VERSION="$version" -t "$builder" dist
docker build -f docker/Dockerfile --target runtime --build-arg VERSION="$version" -t "$runtime" dist
```

Maintainers can run `python3 -B docker/smoke.py dist` with Python 3 and Docker. The [native jobs](../.github/workflows/web-sdk.yml) compile and serve a [Composer fixture](../docker/fixture/public/index.php), check curl and SQLite, scan the final layers and history, and verify state permissions, overrides, probes and worker shutdown. Only the [tag release workflow](../.github/workflows/release.yml) can publish the saved pairs. It verifies both architecture digests in each index and attaches the digest file to the release. On first publication, check package visibility and anonymous pulls before distributing the references.
