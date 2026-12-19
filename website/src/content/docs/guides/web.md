---
title: Serve a Composer app
description: Preview an existing project with phpc serve and export the same application as a web executable.
---

From an installed Composer project with `public/index.php`, run

```sh
phpc serve
```

Open the printed URL, normally [http://127.0.0.1:8000/](http://127.0.0.1:8000/). The Rust server starts two PHP workers by default. You can try it even if phpc finds no functions to compile natively.

Use the [Laravel guide](../laravel/) for Blade and Vite. To build without installing a local toolchain, use [Docker Compose](../docker/).

## Prepare a fresh checkout

Install the [full SDK and build prerequisites](https://github.com/nWidart/phpc/blob/main/docs/sdk.md). Composer 2 needs PHP on your PATH. Check the [extension requirements](https://github.com/nWidart/phpc/blob/main/docs/sdk.md#check-extension-requirements) for your application.

In a trusted checkout with `composer.lock`, install production dependencies and inspect the files phpc will package.

```sh
composer install --no-dev --optimize-autoloader --no-plugins --no-scripts
phpc audit public/index.php
```

Review [packaging blockers](../audit/) and unresolved includes. Prepare any generated files your project needs. Build the frontend before starting the server. Keep secrets and writable data outside the public directory and supply configuration through the runtime environment.

## Preview changes

Run `phpc serve` again after stopping with Ctrl-C. It reuses unchanged builds and checks for changes at startup. Restart after editing PHP, templates or assets. If the port is busy, use `phpc serve --port 0` and open the URL it prints.

Check a route that uses your database, then check a stylesheet and a form submission. A ready server can still return an application error. See [startup failures](https://github.com/nWidart/phpc/blob/main/docs/serve.md#resolve-startup-failures) for missing dependencies, extensions or assets.

## Export one executable

Choose a fresh destination outside the checkout. For the standard layout, run

```sh
phpc build --web --composer public/index.php -o ../site
../site --port 8080
```

For a custom entry at `front.php` and assets in `static/`, use `phpc serve --entry front.php --public-root static` for preview and `phpc build --web --public-root static --composer front.php -o ../site` for export.

Copy just `site` to a host with the same OS, CPU architecture and [compatible system libraries](https://github.com/nWidart/phpc/blob/main/docs/sdk.md#deploy-and-upgrade). Supply the same runtime configuration and external storage. The host can run `./site` without PHP, phpc, Composer or the checkout.

Check [server settings and limits](../../reference/web/) before testing beyond loopback. Keep this experimental server off the public internet.
