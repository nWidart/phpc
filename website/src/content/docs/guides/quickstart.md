---
title: Quickstart for an existing web app
---

**Experimental, for local testing.** Start in a trusted, configured Composer app with a dedicated `public/index.php`, committed lockfiles and working external services. Use ready-made public assets for plain PHP. For Laravel 13 use the standard bootstrap, Blade and Vite. Check [required extensions](../sdk/#check-extension-requirements) and keep secrets outside the build. Providers and frontend scripts can execute code.

Choose one path. [Release v0.2.0](https://github.com/nWidart/phpc/releases/tag/v0.2.0) includes the SDK and both Docker starters. For unreleased revisions, developers can use [CI SDK archives](../sdk/#download-and-verify) and [local Docker images](../docker-builds/#build-a-local-pair). The [first-page checks](../../benchmarks/reports/web-first-page/) used packaged CI artifacts on macOS arm64 and local Linux arm64 images on Docker Desktop. CI also targets Debian 12 amd64 and arm64. Check the run for your revision.

## CLI quickstart

[Install the phpc SDK](../sdk/#download-and-verify) for the target OS and CPU, and put the installed command on PATH. You need the [C toolchain and libraries](../sdk/#choose-a-target), Composer 2 and, for Vite, Node 24 with npm. The SDK supplies PHP to phpc. Composer also needs PHP on PATH. The compiler-only download lacks the web runtime.

```sh
composer install --no-dev --optimize-autoloader --no-plugins --no-scripts
phpc serve
```

For Laravel replace the last command with the following. First export the existing application key, production settings, service addresses and [session and cache drivers](../laravel-web/#runtime-state). Use a dedicated private state directory outside the checkout. Review the [audit](../laravel-web/#build-and-run) before granting trust.

```sh
npm ci --ignore-scripts
npm run build
phpc audit --laravel public/index.php
: "${APP_KEY:?Export your existing key}"
: "${PHPC_STATE_DIR:?Export an absolute writable state path}"
phpc serve --trust-laravel
```

[Check the page](#check-the-page), then stop with Ctrl-C. Repeat to reuse a build. Restart after edits. To export, choose one command and a fresh destination. Move just the executable to a [compatible system](../sdk/#deploy-and-upgrade) and keep the same runtime configuration and state.

```sh
phpc build --web --composer public/index.php -o ../site
# Laravel instead
# phpc build --web --trust-laravel -o ../site
live=$(mktemp -d)
mv ../site "$live/site"
(cd "$live" && ./site)
```

## Docker quickstart

Use Docker with Linux containers, BuildKit and optionally Compose supporting raw env files and `--wait`. Docker supplies the toolchain and installs dependencies. You can start without `vendor`, a host SDK, PHP, Composer or Node. Commit `composer.lock` and, for Laravel, `package-lock.json` and Vite inputs for `npm run build`.

1. [Verify and unpack](../docker-builds/#download-the-starter) **phpc-docker-composer.tar.gz** or **phpc-docker-laravel.tar.gz** and its checksum outside the app. Copy the four starter files including both dotfiles into the app after checking for conflicts and private build inputs.
2. [Ignore and create .env.docker](../docker-builds/#configure-and-start) from the example. Supply runtime values only. Keep the Laravel key stable and use service names reachable from the container. Store uploads and file sessions under `/var/lib/phpc`. Plain PHP must set its session save path explicitly.
3. Pick one launch method and unique names. Reuse those names for this app's replacements.

```sh
export COMPOSE_PROJECT_NAME=my-site-trial COMPOSE_DISABLE_ENV_FILE=1
docker compose up --build --wait
```

For plain Docker use the same files and settings.

```sh
docker build -t my-site:trial .
docker run -d --name my-site --read-only --tmpfs /tmp:mode=1777,size=64m \
  -v my-site-state:/var/lib/phpc --env-file .env.docker \
  --cap-drop=ALL --security-opt=no-new-privileges \
  -p 127.0.0.1:8000:8080 my-site:trial
```

Stop with `docker compose down` or `docker stop my-site && docker rm my-site`. Keep the volume. Back up state, retain the previous image and check data compatibility before [replacing or rolling back](../docker-builds/#run-on-a-read-only-filesystem).

## Check the page

Open [your app](http://127.0.0.1:8000/). Check its CSS and JavaScript requests, submit a CSRF-protected form with a small upload and follow the redirect. In a private window confirm that the first user's data is absent. Revisit with both cookie jars after restarting. Health checks alone don't run PHP application code.

If startup reports **APP_KEY**, restore the original key from your secret store. phpc never loads the project's .env. Export the key and rerun preview, or correct .env.docker and recreate the container. Check [other startup failures](../preview/#resolve-startup-failures) for dependency, asset or state errors.

The server uses HTTP/1.1 and buffers up to 8 MiB per dynamic request. PHP upload limits also apply. See [runtime limits](../web-builds/#request-handling-and-limits). Review [proxy configuration, resource limits and rollback](../web-operations/) before testing a deployment. The [comparison with PHP-FPM behind Nginx](../../benchmarks/reports/web-fpm/) found lower throughput for mixed cart traffic and higher throughput for large quotes alone. Measure your own route mix.
