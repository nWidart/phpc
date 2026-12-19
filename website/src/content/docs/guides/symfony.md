---
title: Build a Symfony app
---

Use a clean test checkout with Composer 2. Replace `my-app` with its directory. Export your existing `APP_SECRET` in the same shell. Use the same PHP build to compile and run the app. Choose fresh output paths.

```sh
cd my-app
APP_ENV=prod composer install --no-dev --classmap-authoritative
mkdir -p ../build
phpc build --composer bin/console ../build/cli
phpc build --composer public/index.php ../build/web
```

phpc warns about `config/preload.php`, which only OPcache preloading uses. The build leaves out `.env` files. Turn off dotenv and pass the configuration as environment variables:

```sh
export APP_RUNTIME_OPTIONS='{"disable_dotenv":true}'
export APP_ENV=prod APP_DEBUG=0 APP_SECRET="${APP_SECRET:?Export your application secret first}"
export APP_CACHE_DIR="$PWD/../state/cache" APP_LOG_DIR="$PWD/../state/log"
php -d variables_order=EGPCS -d "extension=$PWD/../build/cli/native.so" ../build/cli/app/bin/console about
php -d variables_order=EGPCS -d "extension=$PWD/../build/web/native.so" -S 127.0.0.1:8000 \
  -t ../build/web/app/public ../build/web/app/public/index.php
```

Open `http://127.0.0.1:8000` to test a route. Use this server only for local testing.

To boot the kernel once per web worker instead of once per request, see [persistent workers](../persistent-workers/#run-a-symfony-application).
