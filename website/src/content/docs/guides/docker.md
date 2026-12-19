---
title: Build and run with Docker
description: Start an existing Composer or Laravel application with Docker Compose, compile a script or a page with Docker and run the result on pinned images.
---

This guide covers seven tasks: [start an existing app with Compose](#start-an-existing-app-with-compose), [try a script](#try-a-script), [compile a Linux executable](#compile-a-linux-executable), [pin both images](#pin-both-images), [compile a page](#compile-a-page), [run on a read-only filesystem](#run-on-a-read-only-filesystem) and [build a local pair](#build-a-local-pair) of images.

Use Docker with BuildKit and Linux containers. The experimental images target **linux/amd64** and **linux/arm64**. Use a native builder for the deployment platform. Docker runs Composer, PHP, phpc and the linker inside the builder. The app runs in a single container with a Rust listener and PHP workers.

## Start an existing app with Compose

The starter builds the executable inside Docker. Only Docker and basic file tools are needed on the host. The host needs no PHP, Composer, Node or phpc installation.

Use a trusted checkout with `public/index.php`, `composer.json` and `composer.lock`. For [Laravel 13](../laravel/), also commit `package.json`, `package-lock.json` and the Vite sources. The Laravel starter expects `npm run build` to produce `public/build/manifest.json`. Check [extension requirements](../sdk/#check-extension-requirements) first. Use modern Docker Compose with raw env files and `--wait`.

### Download the starter

Choose **one** archive from a trusted [release](https://github.com/nWidart/phpc/releases) with `phpc-web-images.txt`, such as [v0.2.0](https://github.com/nWidart/phpc/releases/tag/v0.2.0), and download its matching `.sha256` file too.

| Application | Archive | Build inputs |
| --- | --- | --- |
| Composer | `phpc-docker-composer.tar.gz` | Ready-to-serve assets under `public/` |
| Laravel 13 | `phpc-docker-laravel.tar.gz` | `package.json`, `package-lock.json` and Vite inputs for `npm run build` |

The Laravel archive is for a trusted Laravel app with Vite. Review the [build steps](#build-credentials-and-trust) before running it.

In a fresh download directory outside the checkout, verify and unpack the archive. For Laravel, set `name=phpc-docker-laravel`. On macOS, use `shasum -a 256 -c` in place of `sha256sum -c`.

```sh
name=phpc-docker-composer
sha256sum -c "$name.tar.gz.sha256" && tar -xzf "$name.tar.gz"
ls -la "$name"
```

Compare the four files with your project first. Copy `Dockerfile`, `.dockerignore`, `compose.yaml` and `.env.docker.example` into the app root only where absent. Merge any differences manually. Check for alternate Compose files, automatic overrides and a `Dockerfile.dockerignore` that would override the exclusions. The release CLI generates these downloads with both index digests already in the Dockerfile. The Dockerfile pins matching builder and runtime images by digest.

### Generate the same files with phpc

**Already have phpc?** You can generate the same four files instead. Save the [release pins](#pin-both-images) from the same release at `../phpc-web-images.txt`, one directory above your app, or append `--images PATH`. In the app root run one command.

```sh
phpc init --docker
# Or for a trusted Laravel app with Vite
phpc init --docker --trust-laravel
```

Generation runs no application code. It leaves identical files alone and restores missing ones. A conflicting file, symlink, alternate Compose filename or Dockerfile-specific ignore file stops generation before any writes. Generate into an empty directory to compare upgrades. The command never edits Git settings or runtime configuration.

Before the first release with these assets, developers can [build a local pair](#build-a-local-pair) and append `--local` instead of supplying pins. This writes the mutable names `phpc-builder:local` and `phpc-runtime:local`. Use a builder with those local images loaded and reserve this option for testing.

### Configure and start

1. Review the Dockerfile and `.dockerignore`. Check `.dockerignore` for custom secrets, data and caches. It excludes `.env*`, dependencies, storage, SQLite files, bootstrap caches and stale Vite outputs. Keep downloads, dumps and private files outside the context. The Laravel build runs frontend scripts and boots providers to compile Blade. Use trusted code and [build secrets for private dependencies](#build-credentials-and-trust).
2. Add `/.env.docker` to the project's `.gitignore` before storing credentials. Check `git check-ignore -v .env.docker` and ensure it isn't already tracked. Keep the example free of secrets.
3. Keep any existing `.env.docker`. To create a new one in the app root, run

   ```sh
   (umask 077; set -C; cat .env.docker.example > .env.docker)
   ```

   Use unquoted `KEY=value` lines. Compose and `docker run --env-file` pass these settings at runtime. Restrict Docker access and avoid logging resolved Compose configuration.
4. Edit `.env.docker`. Use DNS names reachable from the container for service addresses, such as `DB_HOST=db` for a MySQL service on the same network. Loopback, such as `127.0.0.1`, refers to the app container itself. No keys or databases are created by the starter.
   - **Laravel** needs the existing stable `APP_KEY` from your secret store, `APP_URL` and the database, session and cache [drivers and service addresses](../laravel/#runtime-state). Provision the schema independently. Choose `SESSION_DRIVER=file` and `CACHE_STORE=file` only if appropriate. Keep the key stable across deployments.
   - **Plain PHP** needs an explicit `session_save_path()` before `session_start()` to persist file sessions in a private directory on the state volume.
5. Choose a unique, stable Compose project name per app and environment so replacements reuse the correct volume. Compose can read the checkout's `.env` for interpolation. Disable that behavior for this starter to keep application settings out of Compose interpolation. Use the same exports for subsequent Compose commands.

```sh
export COMPOSE_PROJECT_NAME=my-site-trial COMPOSE_DISABLE_ENV_FILE=1
docker compose up --build --wait
docker compose ps
docker compose exec app /app/site healthcheck
```

Open [the app](http://127.0.0.1:8000/). The health check only tests the listener and workers. Check the real page, CSS and JavaScript responses too. Submit a form.

### Replace or stop the container

Run `docker compose up --build --wait` after code changes. Revisit the page with the same cookies. The named volume at `/var/lib/phpc` preserves state on this host. Keep the key and volume stable. Back up the data and retain the previous image before upgrading.

To replace the container without a rebuild, run `docker compose up --force-recreate --no-build --wait` and revisit with the same cookies.

Use `docker compose down` to stop and remove the containers. **Avoid `down -v`** because it removes the named state volume.

### Change the ports or add a reverse proxy

The default mapping is `127.0.0.1:8000:8080`. The host maps port 8000 on loopback to port 8080 in the container. Set `PHPC_PUBLISH_PORT` and/or `PORT` in the shell invoking Compose to change the host and container ports respectively. Compose sets the listener and mapping together.

For a reverse proxy, save this as `compose.override.yaml` after reviewing any existing overrides. Join the proxy and required services to the same pre-created private Docker network, forward to `app:8080` at the default port and terminate TLS there.

```yaml
services:
  app:
    ports: !reset []
    networks: [proxy]
networks:
  proxy:
    external: true
    name: my-private-network
```

Follow the [operations guide](../web-operations/) to configure forwarded headers, resource limits, shared storage, logging and recovery. For a private test deployment, also review TLS, draining and rollback there. The server is experimental.

### Build credentials and trust

The builder installs locked production packages without Composer scripts or plugins, then generates the optimized autoloader after copying sources. The Laravel variant installs locked frontend dependencies with install scripts disabled, runs the project's Vite build with vendor templates available, then copies the output before `phpc build --web --trust-laravel`. Review the lockfiles, scripts, providers, Blade code and [Laravel audit](../laravel/#check-what-will-ship). The frontend can access the network. The final autoloader and compiler run offline. Use a disposable builder without production credentials. Review built assets for embedded configuration.

For private packages, supply short-lived read-only credentials outside the build context. The Dockerfile mounts them only for the corresponding install. For Compose add the following to your override, deleting both `npmrc` references for plain Composer. Protect the builder and its caches, which can retain private packages.

```yaml
services:
  app:
    build:
      secrets: [composer_auth, npmrc]
secrets:
  composer_auth:
    file: ../auth.json
  npmrc:
    file: ../npmrc
```

### Deploy without Compose

From the same checkout with the starter, run `docker build -t my-site:trial .`. For private dependencies add `--secret id=composer_auth,src=../auth.json` and, for private npm packages, `--secret id=npmrc,src=../npmrc` before the final dot. Run the image with the same runtime configuration and a dedicated state volume.

```sh
image=my-site:trial
docker run -d --name my-site --read-only --tmpfs /tmp:mode=1777,size=64m \
  --mount type=volume,source=my-site-state,target=/var/lib/phpc \
  --cap-drop=ALL --security-opt=no-new-privileges --stop-timeout=10 \
  --env-file .env.docker -p 127.0.0.1:8000:8080 "$image"
docker exec my-site /app/site healthcheck
```

After testing, distribute the same application image through your registry. Set `image` to its full repository reference with the registry-reported `@sha256:…` digest on the destination and repeat the run command without rebuilding. On managed platforms let the platform inject `PORT`, secrets and service addresses. Route to that internal port, keep the same writable mounts and use the binary probe. For local port overrides, [match the mapping to the listener](#run-on-a-read-only-filesystem).

## Try a script

The Docker Hub image includes PHP, a compiler and a demo. Docker picks the native Linux amd64 or arm64 image. To verify the exact release, use the `trial=` reference in `phpc-trial-image.txt` from [GitHub Releases](https://github.com/nWidart/phpc/releases) in place of the tag.

```sh
docker run --rm --network none -e PHPC_TRACE=1 nwidart/phpc-trial:v0.2.0
```

Expect two calls returning 42 and an overflow handled by Zend. Follow the [script tutorial](../../tutorials/first-compile/) to mount your own code. The trial supports `run` and `inspect`. Use the SDK or the web builder for embedded executables.

To try an unreleased revision, run these commands from a phpc checkout. Use `phpc-trial:local` in place of the published image in the tutorials.

```sh
docker build -f docker/cli.Dockerfile -t phpc-trial:local .
docker run --rm --network none -e PHPC_TRACE=1 phpc-trial:local
```

## Compile a Linux executable

Use **phpc 0.2.0 or later** on Apple Silicon macOS or amd64 or arm64 Linux with Docker running. Check that `phpc --help` lists `compile --docker`. Only the `phpc` binary is needed. Choose the smaller compiler archive for your host from [GitHub Releases](https://github.com/nWidart/phpc/releases), verify its SHA-256 and put the extracted binary on PATH. An [installed SDK](../sdk/#download-and-verify) also works. You can skip the local build prerequisites and `doctor` for this workflow.

Save a single file as `hello.php` and choose a new output name.

```sh
echo '<?php echo "Hello from PHP ", PHP_VERSION, PHP_EOL;' > hello.php
phpc compile --docker hello.php -o hello
```

The first build pulls the [pinned v0.1.0 builder](https://github.com/nWidart/phpc/blob/main/src/docker/v0.1.0.txt) from GHCR if needed. That image determines the compiler, PHP and extension versions. Once cached, use `phpc compile --docker --offline hello.php -o hello2` to forbid pulls. Plain `phpc compile` always uses the local toolchain.

**The output is Linux ELF**, including on macOS. It targets Debian 12 with glibc on the client's architecture. Run `./hello` on a [compatible Linux host](../sdk/#deploy-and-upgrade), or try it in the matching runtime container on either platform.

```sh
runtime=ghcr.io/nwidart/phpc-runtime@sha256:410f632af3dedd1d530124ab67c772740637dbc3b23613d56715ed1e8f16e6cf
docker run --rm -i --network none --read-only --tmpfs /tmp:exec,nosuid,nodev \
  --entrypoint sh "$runtime" -ec 'cat >/tmp/hello; chmod 700 /tmp/hello; exec /tmp/hello' < hello
```

Expect `Hello from PHP 8.4.29`. The runtime image is a separate download. Keep the matching [SDK licenses](../sdk/#deploy-and-upgrade) with redistributed binaries.

Use a trusted Docker context. The active daemon receives the script and its basename, even if it runs remotely. The unprivileged builder has no network access or project mounts. Use a simple filename such as `hello.php`. Sibling files, includes and Composer dependencies are outside this workflow. The client checks the architecture and transfer checksum before saving the executable. It never runs the output.

## Pin both images

Choose a trusted [release](https://github.com/nWidart/phpc/releases) that includes `phpc-web-images.txt`. Save that file outside your app directory and keep it with your deployment configuration. Use the `builder=` and `runtime=` entries together. These are immutable multi-platform references for `ghcr.io/nwidart/phpc-builder` and `ghcr.io/nwidart/phpc-runtime`. The four architecture-specific lines identify the underlying images. Each version tag matches the [phpc SDK](../sdk/) from that release.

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

The builder starts in `/build` with the SDK installed at `/opt/phpc`. Both images use Debian 12 and glibc. The runtime includes CA roots, the [full profile's shared libraries](../sdk/#deploy-and-upgrade) and SDK notices. Check your own application and dependency licenses before distributing it. Inspect the linked libraries with `docker run --rm --entrypoint ldd my-site:trial /app/site`.

For a Composer application, copy the manifests, lockfile and required source directories into the build stage. Run `composer install --no-dev --no-plugins --no-scripts --optimize-autoloader` there before compiling. Review any scripts or plugins you need to enable. For Laravel, follow the [audit and trusted build steps](../laravel/#check-what-will-ship), copy built Vite assets from a separate frontend build and use `phpc build --web --trust-laravel -o /site`. Keep the full profile unless you have checked all [required extensions](../sdk/#check-extension-requirements).

Exclude secrets, local dependencies, caches, data and Git metadata from the build context with `.dockerignore`. Use BuildKit secret mounts for private downloads and keep production credentials out of build arguments and layers. Treat build caches as sensitive. Compiled strings, templates and public assets can still disclose values. Only copy the executable into the runtime.

## Run on a read-only filesystem

Run the `my-site:trial` image from [Compile a page](#compile-a-page).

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
- Supply [Laravel state and configuration](../laravel/#runtime-state), including a stable external `APP_KEY`, at runtime. Terminate TLS separately. Set the stop timeout above the [drain timeout](../web-builds/#run-the-executable).
- Use `docker stop my-site` to send SIGTERM and `docker rm my-site` to remove the stopped container. Reuse the volume on replacement. Back up state before upgrades.

To update, take **both** references from the new release, rebuild dependencies and the executable, then smoke-test the new application image against disposable state. Deploy that tested app by digest. Keep the previous pair and application digest for rollback and check data compatibility before switching back.

## Build a local pair

From a phpc checkout matching the SDK, unpack the trusted [phpc SDK artifact](../sdk/#download-and-verify) for your Linux architecture into `dist/`. Leave the inner archive and its checksum intact. Use a directory containing just those two files.

```sh
version=v$(sed -n 's/^version = "\(.*\)"/\1/p' Cargo.toml | head -1)
builder=phpc-builder:local
runtime=phpc-runtime:local
docker build -f docker/Dockerfile --target builder --build-arg VERSION="$version" -t "$builder" dist
docker build -f docker/Dockerfile --target runtime --build-arg VERSION="$version" -t "$runtime" dist
```

Maintainers can run `python3 -B docker/smoke.py dist` with Python 3 and Docker. The [native jobs](https://github.com/nWidart/phpc/blob/main/.github/workflows/web-sdk.yml) compile and serve a [Composer fixture](https://github.com/nWidart/phpc/blob/main/docker/fixture/public/index.php), check curl and SQLite, scan the final layers and history, and verify state permissions, overrides, probes and worker shutdown. Only the [tag release workflow](https://github.com/nWidart/phpc/blob/main/.github/workflows/release.yml) can publish the saved pairs. It verifies both architecture digests in each index and attaches the digest file to the release. On first publication, check package visibility and anonymous pulls before distributing the references.
