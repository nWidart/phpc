---
title: Package a Composer project
---

For a web executable, [serve a Composer app](../web/) or [build with Docker](../docker/). This guide builds a directory for use with a matching PHP installation.

For a framework app, follow the [Laravel](../laravel/) or [Symfony](../symfony/) guide. Each covers writable state, environment variables and the web entry point.

## Inspect the file list

Start in a trusted, clean Composer 2 project with the default `vendor/` layout. Replace `console.php` with your entry path throughout.

```sh
composer install --no-dev --classmap-authoritative
phpc discover console.php
```

Check the JSON for missing files and unresolved includes. phpc starts at the nearest parent `composer.json`. It includes installed packages, even unused ones, and follows simple literal includes. Check dynamic paths yourself.

## Build and run

Choose a new directory outside the project.

```sh
phpc build --composer console.php ../build-cli
php -d "extension=$PWD/../build-cli/native.so" ../build-cli/app/console.php
```

Use the same PHP build. Test from another directory with the source tree unavailable. Check templates, translations and any files loaded at runtime. Keep secrets and writable state outside the build.

For one distributable file, [build an executable](../executable/). See the [discovery rules](https://github.com/nWidart/phpc/blob/main/docs/composer.md#discovery) for the full file list.
