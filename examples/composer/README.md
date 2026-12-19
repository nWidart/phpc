# Offline Composer example

With the autoloader generated, `phpc discover main.php` lists the automatically selected files. Use `phpc standalone --composer main.php output` for a physical project tree. The explicit VM commands below demonstrate a different format with compiled modules. See [Composer mode](https://nwidart.github.io/phpc/guides/composer/).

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

## Run the same application from VM modules

Build phpc in release mode first. This example uses a class map so the autoloader can look up the class without a physical PHP file. From the repository root, choose a fresh output directory.

```sh
COMPOSER_DISABLE_NETWORK=1 composer --working-dir=examples/composer dump-autoload \
    --no-interaction --no-plugins --no-scripts --no-dev --classmap-authoritative
target/release/phpc pack examples/composer/main.php calculator.vm \
    src/Calculator.php vendor/autoload.php vendor/composer/ClassLoader.php \
    vendor/composer/autoload_real.php vendor/composer/autoload_static.php
PHPC_TRACE=1 target/release/phpc exec calculator.vm
```

The test repeats this in a private directory, deletes the entire source tree and checks the compiled run against stock PHP. Paths in reflection and exceptions start with `/__phpc__/`. The specific generated modules above were tested with Composer 2.10.3. The [bundle limits](https://nwidart.github.io/phpc/guides/compiled-bundles/) apply.

## Build a standalone CLI on macOS

After the authoritative class map command above, run the following from the repository root with a new output filename.

```sh
target/release/phpc standalone examples/composer/main.php target/calculator \
    src/Calculator.php vendor/autoload.php vendor/composer/ClassLoader.php \
    vendor/composer/autoload_real.php vendor/composer/autoload_static.php
PHPC_TRACE=1 ./target/calculator
```

The [standalone executable](https://nwidart.github.io/phpc/guides/executable/#macos-launcher) embeds the runtime and all six PHP modules. The example runs without the original Composer tree.
