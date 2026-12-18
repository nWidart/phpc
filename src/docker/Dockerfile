FROM @builder@ AS dependencies
COPY composer.json composer.lock ./
RUN --mount=type=cache,target=/var/cache/composer,sharing=locked \
    --mount=type=secret,id=composer_auth,target=/root/.composer/auth.json \
    COMPOSER_HOME=/root/.composer COMPOSER_CACHE_DIR=/var/cache/composer \
    composer install --prefer-dist --no-dev --no-autoloader --no-plugins --no-scripts --no-interaction
@frontend@
FROM dependencies AS build
COPY . .
@assets@RUN --network=none composer dump-autoload --no-dev --optimize --no-plugins --no-scripts
RUN --network=none phpc build --web @mode@ public/index.php -o /site

FROM @runtime@
COPY --from=build --chmod=0555 /site /app/site
