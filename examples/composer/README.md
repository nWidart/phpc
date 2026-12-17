# Offline Composer example

From the repository root, run `cargo test --test composer`. The test copies
the example into a temporary directory, generates a PSR-4 loader with Composer 2
and runs both PHP and `phpc` from a sibling directory. No packages are required.
If the test prints a skip message, install Composer 2, put `composer` on your
`PATH` and rerun the command.

To see the output yourself, run these commands from the repository root.

```sh
app=$(mktemp -d)
(cd examples/composer && cp -R composer.json main.php src "$app/")
COMPOSER_DISABLE_NETWORK=1 composer --working-dir="$app" dump-autoload \
    --no-interaction --no-plugins --no-scripts --no-dev
php -n "$app/main.php"
PHPC_TRACE=1 cargo run --quiet -- run "$app/main.php"
rm -rf "$app"
```

Composer loads `Demo\Calculator` when the entry script calls `sum`. The class
passes `'40'` to the global `add` function from a weakly typed file, so PHP
converts it to an integer and the native helper returns 42. The strict entry
rejects the same string, and even the weak caller fails with `'forty'`. Both
argument errors occur before dispatch. Adding one to `PHP_INT_MAX` falls back
to PHP, where the resulting float violates the declared `int` return type.

The two runs should print identical results, reflection locations and errors.
The hybrid run also writes these lines to stderr.

```text
phpc_native_0 native
phpc_native_0 fallback
```
