---
title: Choose native wrappers from a CLI run
---

Use `phpc profile` on a **trusted** workload to count calls to declarations
that phpc can compile. Then pass the JSON file to a build. The compiler
keeps native loops even when training misses them. Other unobserved functions
remain callable in PHP. Builds without `--profile` keep their usual selection.
Counts describe one execution and say nothing about the time saved or spent.

## Try a reusable build

Use the [normal toolchain](https://github.com/nWidart/phpc/blob/main/CONTRIBUTING.md#set-up) with the same phpc,
PHP CLI and matching php-config throughout. In a fresh directory, with
`phpc` on PATH, run the following. These examples use one-line functions,
which the default [scalar entry rule](../../explanation/function-discovery/#scalar-entry-costs)
keeps in Zend. `PHPC_COST_MODEL=0` turns that rule off so that the profile
alone decides.

```sh
export PHPC_COST_MODEL=0
cat > main.php <<'PHP'
<?php declare(strict_types=1);
function cold(int $n): int { return $n - 1; }
function hot(int $n): int { return $n + 1; }
$f = $argv[1];
echo $f(4), "\n";
PHP
phpc profile main.php calls.json -- hot
phpc build --profile calls.json main.php out 2> decisions.jsonl
PHPC_TRACE=1 php -n -d "extension=$PWD/out/native.so" out/main.php hot
PHPC_TRACE=1 php -n -d "extension=$PWD/out/native.so" out/main.php cold
```

The training run prints `5`. The built program prints `5` with a
`phpc_native_0 native` trace for `hot`, and `3` with no trace for `cold`.
A single-file build with no selected wrappers produces just `main.php`. Run
that file with `php -n` and omit the extension flag.

Arguments after `--` go to the original script. The profiler launches
`php -n -f` with a temporary Zend observer extension and inherits stdin,
stdout and stderr. It executes real side effects. Programs that inspect
loaded extensions, memory or timing can observe instrumentation. Use
UTF-8 sources and one CLI process. Forked workers and subprocesses do
not contribute counts. A PHP failure or nonzero exit passes through
without publishing a profile. Choose a new filename for each collection.

## Composer applications

Run these commands in a new directory with Composer 2. Use a trusted,
installed [Composer project](../composer/) for your own workload. Keep
profiles and build outputs outside the discovered files.

```sh
mkdir src
printf '%s\n' '{"autoload":{"psr-4":{"Demo\\":"src/"}}}' > composer.json
cat > src/Price.php <<'PHP'
<?php declare(strict_types=1);
namespace Demo;
final class Price {
    public static function sale(int $n): int { return $n - 1; }
    public static function full(int $n): int { return $n + 1; }
}
PHP
cat > main.php <<'PHP'
<?php
require __DIR__.'/vendor/autoload.php';
$method = $argv[1];
echo Demo\Price::$method((int)$argv[2]), "\n";
PHP
composer install --no-dev --no-plugins --no-scripts
phpc profile --composer main.php calls.json -- full 4
phpc build --composer --profile calls.json main.php out 2> decisions.jsonl
PHPC_TRACE=1 php -n -d "extension=$PWD/out/native.so" out/app/main.php full 8
PHPC_TRACE=1 php -n -d "extension=$PWD/out/native.so" out/app/main.php sale 8
```

Training prints `5`. The two held-out calls print `9` with a native trace
and `7` with no trace. The autoloader resolves both methods normally.
Training and building use the same discovery and cross-file analysis.
Supply only the entry. Blade templates stay outside native selection.
For [selected dependencies](../composer/#native-dependency-selection), set
`PHPC_NATIVE_VENDOR` to the same package names during training and building.
These packages use scalar cost selection even when the application does
not. Even with zero candidates, the build still produces
the usual `app/` tree and `native.so`.

Use this option with plain reusable Composer builds only. Laravel
specializations, standalone Composer builds and explicit module lists
cannot consume this profile. Keep the installation stable throughout.
Collection checks the inventory again after PHP exits. A failed check
leaves no profile, and a mismatched build leaves no output directory.

## Explicit embedded modules

Set up the [embedded SDK](../toolchain/) and export `PHPC_EMBED_RUNTIME`.
For an entry that loads `lib.php` relative to its own directory, use the
same explicit module set in both commands.

```sh
phpc profile --embedded main.php linked.json lib.php -- hot
phpc standalone --embedded --profile linked.json main.php app lib.php
./app hot
```

Training uses the SDK's PHP CLI with `-n` on the original files. The
executable uses the regular embedded runtime. Use its default settings
and full module registry. Custom directives, automatic extension selection,
Composer discovery, packs and other standalone modes are outside this
workflow. Only listed files participate. Keep dependencies and inputs
stable while profiling.

## Read the decisions

The build writes one JSON object per candidate to stderr, in declaration
order within each module. Other compiler diagnostics also use stderr.
Each decision gives `module`, `function`, `line`, `calls`, `emit` and `reason`.

- `observed` keeps an entry called at least once, including dynamic calls.
- `unobserved_loop` keeps a zero-count wrapper containing a counted loop,
  a `foreach` reduction or a fused JSON operation over rows.
- `unobserved` leaves other zero-count entries in PHP unless required below.
- `inline_only` applies the default [scalar entry rule](../../explanation/function-discovery/#scalar-entry-costs)
  unless `PHPC_COST_MODEL=0`. Even a frequently called method such as
  `return $limit - strlen($target);` stays in PHP for direct calls.
  A higher call count cannot override this decision.
- `binding` preserves targets needed by linked call guards, even when
  training never loaded the target.
- `json_dependency` retains a decoder or consumer needed by a selected
  wrapper, including when training failed validation before reaching it.

A call count cannot predict the number of iterations on a new input.
For example, training a shipping app on domestic quotes can miss an
express rate that later processes thousands of parcels. Keeping the loop
trades some generated code and possible overhead on short inputs for native
execution on that path. This rule applies to all three profile modes,
including under the default scalar entry rule. A linked guard or JSON dependency
takes precedence in the report. No trip counts are collected. See the
[shipping comparison](../../benchmarks/reports/composer-profile-loops/) for the tradeoffs.

Selection runs after inlining. A removed entry can still contribute its
body to another kernel. All original native checks and PHP replay paths
remain in force, including for inputs absent from training. The observer
matches named functions and methods. It cannot attribute anonymous closures
or arrow functions, so their profile counts stay at zero.

## Profile format 1

The JSON contains `format`, `embedded`, `compiler_sha256`, `php` (version
and binary SHA-256), `cost_model` and `files`. For explicit files the entry
comes first, then modules sorted by relative name. Each file has its module
name and SHA-256 hashes of the canonical path and exact source bytes in
`path_sha256` and `source_sha256`, plus an ordered `entries` array. Each entry
holds the qualified function or declaring method name, declaration line and unsigned
32-bit call count. No argument values, return values or call stacks are
recorded. Treat names and counts as potentially sensitive.

Composer profiles also contain `composer_sha256`. It covers the canonical
root, relative entry, selected package names, sorted inventory paths and exact contents, including
`composer.json`, generated autoloaders, installed package metadata, vendor
files and resources. The presence and contents of a regular `composer.lock`
also count, even when it is outside the packaged tree. Recollect after
regenerating autoload files or changing any of these inputs. The `files`
array lists application and selected vendor units sent to the linker in sorted project
order. It can be empty, and a non-strict entry need not appear there.

Limits are 1 MiB per profile, 4,096 candidates total and 512 bytes per
qualified name. Explicit embedded builds allow up to 64 files including
the entry. Overflow invalidates collection. The build checks the complete
declaration list, identities, target and cost setting.
Recollect after moving or editing sources or changing either binary.
The file is unsigned. Use trusted profiles since a valid count can be
edited to influence wrapper selection.
