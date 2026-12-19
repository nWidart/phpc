# Source-free Composer dependencies

**Result:** A relocated `standalone --embedded --composer` executable matches
stock PHP for a small Composer application with a transitive dependency.
The application includes a native method, Zend-only dynamic PHP, a template
and bundled data. It has no readable PHP source. Two discovery gaps remain:
root data outside the conventional directories and computed includes of
files outside them.

This offline check covers one fixture. It does not establish support for
arbitrary Composer applications.

## Reproduce

Run from the repository root with Python 3.9+, a C toolchain, Rust,
Composer 2 and the [embedded SDK](https://nwidart.github.io/phpc/guides/toolchain/).
With cached Cargo dependencies, no step needs network access.

~~~sh
fixture=compatibility/applications/source-free-dependencies
python3 -B "$fixture/test_check.py"
CARGO_BUILD_JOBS=2 cargo build --offline --locked
export PHPC_EMBED_RUNTIME="$PWD/target/php-embedded/install"
python3 -B "$fixture/check.py" --phpc target/debug/phpc
~~~

Set `PHPC_EMBED_RUNTIME` to your SDK installation if it differs. Pass
`--composer PATH` if Composer is not on `PATH`. The driver exits 0 when
every result matches the record below, including the gaps. Any other
result exits 1 with the first difference. Setup errors exit 2. A gap that starts to match stock
also fails, so the record and this page must be updated together.

The first command tests the driver itself. It injects changed exit status,
stdout and stderr, readable source, a missing module and a closed gap.

## The fixture

- [The application](app/composer.json) requires only
  `phpc-fixture/invoice`. That package requires `phpc-fixture/money`.
  Both come from [local path packages](packages/), so Packagist is
  disabled. Composer runs with the SDK PHP under `-n`, without network,
  plugins or scripts. Composer mirrors the packages into `vendor`. The
  driver then deletes the package sources and checks the installed names
  and versions.
- `App\Pricing::subtotal()` is an eligible integer loop. The workload calls
  it directly and through `call_user_func`. A call with `PHP_INT_MAX`
  overflows and replays the PHP body, which raises the same `TypeError`.
- Zend runs the dynamic code. This includes a formatter class named at run
  time, a magic `__call` method, a closure passed to `array_map` and
  `eval`. An unknown magic method throws `BadMethodCallException`. The
  entry catches it, writes the message to stderr and exits 3.
- The money package loads an eager Composer file. That file reads a
  bundled JSON currency table. The application reads `config/app.php` and
  renders `templates/receipt.phtml` through a computed include.

## What the driver checks

Each process gets a fresh working directory, home and temporary directory,
and an empty `PATH`. Each run must leave its working directory empty.

1. **Stock behavior.** The SDK CLI runs [the entry](app/main.php) with
   `-n`. The quote must match a fixed exit status, stdout and stderr. Every
   probe below must succeed. Every included file must be readable.
2. **Inventory.** `phpc discover` must find both packages without a
   manual list. It must report exactly two unresolved include warnings.
   `phpc audit` must block nothing. Its modules and resources must match
   the exact lists in [check.py](check.py).
3. **Negative controls.** Two changed copies must fail before an output
   file is written. One adds `<?php` to an unreviewed text resource in the
   money package. The other deletes the installed money package.
4. **Relocation.** The build log must map one native function, 20 VM
   modules and 5 resources. The driver moves the executable, then deletes
   the build directory, the installed project and the compiler scratch
   space. The executable must not contain the build directory path.
5. **Behavior.** The moved executable must match the stock exit status,
   stdout and stderr byte for byte.
6. **Source.** A probe lists the included files. The moved executable must
   load the same 13 modules under `/__phpc__/`, and none can be read.
7. **Dispatch.** A separate run sets `PHPC_TRACE=1` and `PHPC_VM_TRACE=1`.
   After the trace lines are removed, the output must match stock. The
   VM trace must list 14 modules in a fixed order. The native trace must
   be exactly two `native` hits and one `fallback`.

## Refusals and gaps

Stock PHP passes all four probes. The moved executable prints a stream
warning for each one.

| Probe | Moved exit | Kind | Cause |
| --- | --- | --- | --- |
| `reflect-source`: `file()` on `ReflectionMethod::getFileName()` | 255 | Refused | Compiled modules have no source stream, by design |
| `tokenize`: `token_get_all()` on the source of a class | 255 | Refused | Same |
| `config-data`: read `config/labels.ini` | 255 | Gap | Discovery takes only PHP files from the root `config/` directory |
| `dynamic-include`: include `partials/footer.php` from a computed path | 0 with two warnings | Gap | Discovery warns about the include. It does not scan `partials/` |

The refusals are the [source-free contract](https://nwidart.github.io/phpc/guides/audit/#logical-paths).
To close a gap, the runtime needs one of these changes. The fixture does
not change shared runtime code.

- Package non-PHP data from the root `config/` directory, or let a
  [resource policy](https://nwidart.github.io/phpc/guides/audit/#select-extensionless-scripts-and-omit-unused-resources)
  add exact resource paths. The policy accepts only `modules` and `exclude`.
- Let the policy add PHP modules with an extension, or treat an unresolved
  include warning as a strict build blocker. Today the build succeeds and
  the include fails only at run time.

A workaround for both gaps is to move the files into a scanned location,
such as `lang/` for data or a PSR-4 directory for PHP.

[#298](https://github.com/nWidart/phpc/issues/298) tracks the separate
`__halt_compiler()` payload refusal.

## Observations

On 2026-12-19 the driver passed on macOS 27.2.1 arm64 with phpc at
`7339e8f` (debug build). The SDK reported PHP 8.4.29 and
`phpc-8.4.29-darwin-aarch64-v2`. Composer was 2.10.3. Two consecutive
runs gave the same result.
