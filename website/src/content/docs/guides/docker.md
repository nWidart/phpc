---
title: Deploy with Docker Compose
description: Build an existing Composer or Laravel application with Docker, check the page and preserve state when replacing the container.
---

Use Docker with BuildKit, Linux containers and a recent Compose with raw env files and `--wait`. The starter builds the executable inside Docker. The host needs no PHP, Composer, Node or phpc installation. Use a native Linux amd64 or arm64 builder for the target.

## Choose a starter

Start with a trusted checkout containing `public/index.php`, `composer.json` and `composer.lock`. Pick one archive from [v0.2.0](https://github.com/nWidart/phpc/releases/tag/v0.2.0) and download its matching `.sha256` file.

| Application | Archive | Build inputs |
| --- | --- | --- |
| Composer | `phpc-docker-composer.tar.gz` | Ready-to-serve assets under `public/` |
| Laravel 13 | `phpc-docker-laravel.tar.gz` | `package.json`, `package-lock.json` and Vite inputs for `npm run build` |

In a fresh directory outside the app, verify and unpack the download. For Laravel, set `name=phpc-docker-laravel`. On macOS, use `shasum -a 256 -c` in place of `sha256sum -c`.

```sh
name=phpc-docker-composer
sha256sum -c "$name.tar.gz.sha256" && tar -xzf "$name.tar.gz"
ls -la "$name"
```

Compare `Dockerfile`, `compose.yaml`, `.dockerignore` and `.env.docker.example` with the app root. Copy missing files and merge existing ones manually. Check for Compose overrides and `Dockerfile.dockerignore`. The Dockerfile pins matching builder and runtime images by digest.

**Already have phpc?** You can generate the same four files instead. Save `phpc-web-images.txt` from the same release one directory above your app. In the app root run `phpc init --docker` for Composer or `phpc init --docker --trust-laravel` for Laravel. Generation stops on conflicts before writing files.

## Configure the app

Review the Dockerfile and `.dockerignore`. Keep private files out of the build context. The Laravel build runs frontend scripts and boots providers to compile Blade. Use trusted code and [build secrets for private dependencies](https://github.com/nWidart/phpc/blob/main/docs/docker.md#build-credentials-and-trust).

Add `/.env.docker` to `.gitignore`. Run `git check-ignore -v .env.docker` and confirm that the file is untracked before adding credentials. Keep your existing runtime file. To create a new one in the app root, run

```sh
(umask 077; set -C; cat .env.docker.example > .env.docker)
```

Edit `.env.docker` using unquoted `KEY=value` lines. Use service addresses reachable from the container. Inside the container, `127.0.0.1` points to the app itself.

- **Laravel** needs the existing `APP_KEY`, `APP_URL`, database, session and cache settings. Provision the schema separately. Keep the key stable across deployments.
- **Plain PHP** needs an explicit `session_save_path()` before `session_start()` to persist file sessions in a private directory on the volume.

## Start and verify

Choose a unique, stable project name. Use the same exports for subsequent Compose commands. Disabling automatic `.env` loading keeps application settings out of Compose interpolation.

```sh
export COMPOSE_PROJECT_NAME=my-site-trial COMPOSE_DISABLE_ENV_FILE=1
docker compose up --build --wait
docker compose exec app /app/site healthcheck
```

Open [your app](http://127.0.0.1:8000/). The host maps port 8000 on loopback to port 8080 in the container. Set `PHPC_PUBLISH_PORT` in the shell to change the host port. Check an actual page, its assets and a form submission. The health check only tests the listener and workers.

## Replace or stop the container

Run `docker compose up --build --wait` after code changes. Revisit the page with the same cookies. The named volume at `/var/lib/phpc` preserves state on this host. Back up the data and retain the previous image before upgrading.

Use `docker compose down` to stop. **Avoid `down -v`** because it removes the state volume.

For a private test deployment, [connect a reverse proxy](https://github.com/nWidart/phpc/blob/main/docs/docker.md#configure-and-start) and review [TLS, shared storage, draining and rollback](https://github.com/nWidart/phpc/blob/main/docs/web-operations.md). The server is experimental.
