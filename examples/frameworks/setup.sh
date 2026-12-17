#!/bin/sh
set -eu

if [ "$#" -ne 1 ] || [ -z "$1" ]; then
    echo "Usage: $0 OUTPUT_DIRECTORY" >&2
    exit 2
fi

fixtures=$(cd "$(dirname "$0")" && pwd)
mkdir -p "$1"
out=$(cd "$1" && pwd)
for project in symfony laravel; do
    if [ -e "$out/$project" ] || [ -L "$out/$project" ]; then
        echo "Choose a fresh output directory. $out/$project already exists." >&2
        exit 1
    fi
done

install_packages() {
    composer --no-plugins --no-scripts --no-interaction --working-dir="$1" install \
        --prefer-dist --no-dev --no-progress --classmap-authoritative
}

mkdir -p "$out/symfony/app/Services"
(cd "$fixtures/symfony" && cp composer.json composer.lock console.php "$out/symfony/")
cp "$fixtures/laravel/app/Services/Pricing.php" "$out/symfony/app/Services/"
install_packages "$out/symfony"

composer --no-plugins --no-scripts --no-interaction create-project \
    --prefer-dist --no-install laravel/laravel "$out/laravel" v13.11.0
mv "$out/laravel/bootstrap/app.php" "$out/laravel/bootstrap/skeleton.php"
(cd "$fixtures/laravel" && cp -R app bootstrap resources routes composer.lock request.php "$out/laravel/")
rm -rf "$out/laravel/storage" "$out/laravel/bootstrap/cache"
install_packages "$out/laravel"
