# Composer call coverage

The [driver](../measure.py) compares four short CLI programs under stock PHP,
a default `phpc build --composer` and the same build with `PHPC_COST_MODEL=1`.
The lockfile pins Monolog 3.14.0, PHP-Parser 5.10.0 and Guzzle PSR-7 3.7.0.
By default phpc leaves the Composer dependencies in Zend. The programs
use local data only. Call counts include autoloading and give every invocation
equal weight. They do not measure execution time.

## Run the matrix

Use Python 3.9+, Composer 2, a C compiler and matching PHP 8.3 or 8.4 NTS
and `php-config` on PATH. PHP needs tokenizer under `php -n`. From the
repository root, install from a populated Composer cache. For the first
install with network access, omit `COMPOSER_DISABLE_NETWORK=1`.

```sh
cargo build --release --locked
COMPOSER_DISABLE_NETWORK=1 composer install --working-dir=benchmarks/coverage/apps \
  --prefer-dist --no-dev --no-plugins --no-scripts --no-interaction
python3 -B benchmarks/coverage/test_measure.py
python3 -B benchmarks/coverage/measure.py > target/coverage.json
```

Use `--phpc PATH` to select a different compiler. The driver clears inherited
`PHPC_*` settings and checks installed package names, versions and distribution
references against the lock. It emits JSON only after every check passes.
The report includes the PHP version and SHA-256 hashes of the compiler,
lockfile, entry sources and stock stdout.

For the optional PHP 8.4.29 [embedded SDK](https://nwidart.github.io/phpc/guides/toolchain/), export
`PHPC_EMBED_RUNTIME` and run the following command using the matching host PHP.

```sh
python3 -B benchmarks/coverage/measure.py --embedded > target/coverage-embedded.json
```

Both policies build from disposable copies with the [packaging policy](../policy.json).
It declares the extensionless PHP-Parser CLI as code and omits three package
READMEs containing PHP examples. The driver moves each executable, deletes
its source copy and runs with an empty PATH. It checks stdout, exit status,
entry and autoloader VM loads, helper mappings and dispatch counts. The
embedded check records module loads only. It has no PHP observer of its own.

## Workloads

Run each with `php -n benchmarks/coverage/apps/FILE.php`. Each checks its
result even when PHP assertions are off.

- [php-parser.php](php-parser.php) parses a controller and lists public actions in name order.
- [monolog.php](monolog.php) filters, interpolates and formats import records in memory without timestamps.
- [psr7.php](psr7.php) rejects a private path and verifies a serialized partial download.
- [targets.php](targets.php) parses OPTIONS, CONNECT and GET requests and checks the remaining request-target budget.

Expected stdout in that order is

```text
createAction, showAction
INFO orders.csv imported=40 rejected=0
WARNING returns.csv imported=11 rejected=3
206 bytes 7-11/12
42,3
{"OPTIONS":55,"CONNECT":40,"GET":49}
```

The separate [control](control.php) exercises a small function that the cost
model leaves in PHP. A second function must complete natively once and fall
back on overflow once under both policies. PHP then throws a caught return
type error whose message must match stock. This catches missing instrumentation
even when all four applications select zero helpers. The [tests](../test_measure.py)
also exercise malformed checkout JSON, bad mappings, dropped events, diagnostic
output, nonzero exits and output drift. The live checkout test skips without
the release build or installed packages.

## Read the JSON

Each entry in `apps` and the separate `control` has `stock`, `default` and
`cost_model` results. Each contains per-definition `functions`, `kernels_built`
and summaries under `groups`.

- The temporary [Zend observer](../observer.c) counts user functions, methods
  and closures by defining file, starting line and qualified name. It excludes
  top-level scripts, include frames and internal functions. Closures sharing
  a scope and line share a row. It records no arguments or return values.
- For an unscoped `{closure}` in the entry file, the driver checks the
  compiler's `{closure}@line:offset` against PHP tokens from the original
  source. The reported line must agree with the helper location, and the
  zero-based byte offset must point to the sole `fn` or `function` keyword
  on that line, followed by `(` after comments and whitespace. For example,
  [targets.php](targets.php#L18) has one `fn` at byte 310. The observer
  cannot distinguish byte offsets, so another declaration on the line
  blocks attribution even if named, ineligible or never called. Selected
  closures outside the entry or observed with a class scope are unsupported.
- `app` means the entry file, `vendor` includes Composer itself, and `unknown`
  covers other files. Paths outside the project are hashed. `total` includes
  all three groups. `distinct` counts observed definitions and `selected`
  counts those linked to a helper. Uncalled helpers only affect `kernels_built`.
- `native_share` divides successful native dispatches by **all stock calls in
  that group**. `attempts` sums `native` and `fallback`. `fallback_rate` divides
  fallback events by attempts. A `replay` event means a nested decoder skipped
  a second attempt after an outer fallback. It counts as a PHP call and adds
  no attempt. Empty denominators give JSON `null`.
- Every process must exit successfully and match stock stdout. Unexpected
  diagnostics fail the run. The driver checks dispatch counts with and without
  the observer. It rejects unknown helper IDs, ambiguous mappings, missing
  or extra dispatches and any change in observed PHP calls. A workload that
  inlines nested calls or bypasses selected wrappers needs separate accounting
  before it can join this matrix.

## Check the token maps

After the installation above, run this from the repository root. Compile
the unmodified PHP-Parser class separately and replace only its copy in
a temporary vendor tree. This leaves Composer's default selection unchanged.

```sh
set -eu
work=$(mktemp -d)
cp -R benchmarks/coverage/apps/vendor "$work/vendor"
file="$work/vendor/nikic/php-parser/lib/PhpParser/ParserAbstract.php"
probe=benchmarks/coverage/check_token_map.php
php -n "$probe" "$work/vendor/autoload.php" > "$work/stock"
target/release/phpc inspect "$file"
target/release/phpc build "$file" "$work/build"
cp "$work/build/main.php" "$file"
PHPC_TRACE=1 php -n -d extension="$work/build/native.so" "$probe" \
  "$work/vendor/autoload.php" > "$work/result" 2> "$work/trace"
cmp "$work/stock" "$work/result"
printf 'phpc_native_0 native\nphpc_native_0 native\n' | cmp - "$work/trace"
```

The pinned PHP 7 and PHP 8 grammars build 174 and 175 entries respectively.
Each constructor calls `ParserAbstract::createTokenMap()` once. The probe
checks the maps in iteration order, a valid parse, a syntax error and recovery
on the same parser. Compare within one PHP runtime because token IDs can
change between versions. This check measures correctness and dispatch only.

## Check Guzzle dispatch

Run `python3 -B benchmarks/coverage/measure.py --guzzle` to add a third build for
`targets.php` and `psr7.php`. Only these builds set
`PHPC_NATIVE_VENDOR=guzzlehttp/psr7`. Add `--embedded` for the same checks after relocation.

Read `guzzle.groups.vendor` separately from `guzzle.groups.app`. A package
selection permits analysis. It can still produce zero native vendor calls
under the current cost policy. Inspect the per-function rows for
`Rfc9112::isAsteriskFormRequestTarget` and `Response::getStatusCode` before
comparing with the [historical coverage report](../composer-dispatch.md).
