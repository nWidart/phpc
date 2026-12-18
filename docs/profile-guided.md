# Choose native wrappers from a CLI run

Use `phpc profile` on a **trusted** workload to count calls to declarations
that phpc can compile. Then pass the JSON file to a build. Cold functions
remain callable in PHP. Builds without `--profile` keep their usual selection.
Counts describe one execution and say nothing about the time saved or spent.

## Try a reusable build

Use the [normal toolchain](../CONTRIBUTING.md#set-up) with the same phpc,
PHP CLI and matching php-config throughout. In a fresh directory, with
`phpc` on PATH and `PHPC_COST_MODEL` unset, run the following.

```sh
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
A reusable build with no selected wrappers produces just `main.php`. Run
that file with `php -n` and omit the extension flag.

Arguments after `--` go to the original script. The profiler launches
`php -n -f` with a temporary Zend observer extension and inherits stdin,
stdout and stderr. It executes real side effects. Programs that inspect
loaded extensions, memory or timing can observe instrumentation. Use
UTF-8 sources and one CLI process. Forked workers and subprocesses do
not contribute counts. A PHP failure or nonzero exit passes through
without publishing a profile. Choose a new filename for each collection.

## Explicit embedded modules

Set up the [embedded SDK](embedded.md) and export `PHPC_EMBED_RUNTIME`.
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
- `unobserved` leaves a zero-count entry in PHP.
- `inline_only` applies the existing optional `PHPC_COST_MODEL=1` rule.
- `binding` preserves targets needed by linked call guards, even when
  training never loaded the target.
- `json_dependency` retains a decoder or consumer needed by a selected
  wrapper, including when training failed validation before reaching it.

Selection runs after inlining. A removed entry can still contribute its
body to another kernel. All original native checks and PHP replay paths
remain in force, including for inputs absent from training.

## Profile format 1

The JSON contains `format`, `embedded`, `compiler_sha256`, `php` (version
and binary SHA-256), `cost_model` and `files`. The entry comes first, then
modules sorted by relative name. Each file has its module name, SHA-256
of the canonical path and exact source bytes in `path_sha256` and
`source_sha256`, and an ordered `entries` array. Each entry holds the
qualified function or declaring method name, declaration line and unsigned
32-bit call count. No argument values, return values or call stacks are
recorded. Treat names and counts as potentially sensitive.

Limits are 1 MiB per profile, 64 files total, 4,096 candidates total and
512 bytes per qualified name. Overflow invalidates collection. The build
checks the complete declaration list, identities, target and cost setting.
Recollect after moving or editing sources or changing either binary.
The file is unsigned. Use trusted profiles since a valid count can be
edited to influence wrapper selection.
