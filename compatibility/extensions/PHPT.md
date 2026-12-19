# Extension parity

## Optional CLI extensions for PHPTs

Use [phpt.py](../phpt.py) with reviewed tests and trusted local shared
modules. Probing a shared module executes native code. Put the matching
PHP CLI and build tools on PATH and use an isolated environment. The
options work independently or together. Neither can be used with
`--embedded`.

- `--intl PATH` resolves a local shared module and checks that loading it
  under `php -n` registers `intl`.
- `--opcache` probes `zend_extension=opcache` and verifies that the CLI
  accelerator is active. The module comes from the same PHP extension
  directory used by the VM fingerprint. This option also permits exactly
  `opcache.file_update_protection=1` in PHPT INI sections.

An invalid path, a failed or noisy probe, or a module already loaded under
`php -n` makes preflight exit 2. A PHPT cannot specify a module path in
its INI section.

Only cases declaring the corresponding name in EXTENSIONS receive the
module in SKIPIF, CLEAN, stock PHP and `phpc run`. The wrapper also carries
the selected modules into VM setup and execution. The VM always loads
OPcache for its file cache, so the wrapper avoids loading it twice.
Declaring OPcache enables it for the CLI and sets file update protection
to zero by default, as in the upstream runner's protection setting.
The lock directory stays inside the temporary case directory.

A test requesting one second of protection gets this setting in the
application, including VM execution. The packer retains zero so it can cache
freshly staged modules. The 8.4 offsets test requests one second without
declaring OPcache. Its stock and run processes therefore keep their normal
`php -n` module sets. The general CLI driver keeps file-cache-only mode.
The [pinned OPcache profile](../profiles/README.md) separately checks
`opcache.file_cache_only=0` at both pack and execution time.

## Reproduce the selected cases

Set `PHP_SRC` to the matching trusted release tree and `PHPC` to the
compiler executable. Run from the repository root in a sandbox. This
example assumes intl.so is installed in PHP's extension directory.

```sh
set -- Zend/tests/bug78770.phpt \
       Zend/tests/delayed_early_binding_redeclaration.phpt \
       Zend/tests/gh12366.phpt Zend/tests/gh16508.phpt
if [ "$(php -n -r 'echo PHP_MAJOR_VERSION, ".", PHP_MINOR_VERSION;')" = 8.4 ]; then
    set -- "$@" Zend/tests/lazy_objects/gh23842.phpt \
        Zend/tests/lazy_objects/oss_fuzz_536440507.phpt \
        Zend/tests/offsets/runtime_compile_time_offset_access.phpt
fi
intl=$(php -n -r 'echo ini_get("extension_dir"), "/intl.so";')
python3 compatibility/phpt.py --phpc "$PHPC" --php-src "$PHP_SRC" \
    --local --jobs 1 --timeout 90 --allow-unlimited-memory --json \
    --opcache --intl "$intl" "$@"
```

The memory option matches the baseline. None of these tests requests
unlimited memory. Omit both extension options for the baseline control.

## Report and results

Each enabled option adds the resolved module path under `intl` or
`opcache` and its file digest under `intl_sha256` or `opcache_sha256`.
A result row carries `intl: true` or `opcache: true` when the declared
module was selected after checking all dependencies. These markers can
appear before a SKIPIF or an unsupported directive. They do not prove
execution. The offsets row has no module marker. Disabled options add
no report keys.

Using the local pre-PR release compiler from `91ec255` (SHA-256
`513e4db3c229733f366c3a8b69257a297df6b9ccba5ac09f39acadec9bb9f410`),
the selected rows without the opt-ins reproduced ten missing-extension
skips and one unsupported INI directive. With both options, the same
eleven selections yielded the following strict results.

| PHP | Selected | PASS | FAIL | SKIP | UNSUPPORTED | Run passes | VM passes |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 8.3.38 | 4 | 3 | 1 | 0 | 0 | 4 | 3 |
| 8.4.29 | 7 | 5 | 1 | 0 | 1 | 6 | 5 |

Seven of the ten previously skipped selections passed. The 8.4 offsets
case also passed. On each release `gh16508.phpt` passed run, then pack
returned 255 with the exact stock fatal diagnostic. Both reports record
`pack_diagnostic: "MATCH"` and strict FAIL because VM execution never
started. Both commands exit 1. On 8.4 `gh23842.phpt` requests
`opcache.file_cache_only=0` and stays outside this general CLI selection.
It subsequently passed in the dedicated profile with the source removed.
These are selected reruns and leave the default sweep unchanged.

## Reviewed offline fixtures

[The manifest](fixtures.sha256) pins six original, self-contained PHPTs.
The [checker](check.py) verifies the names and hashes before execution
and checks the reported hashes again. Review the PHP, declared requirements
and expected output before changing any pin. The tests use no external
checkout, database server or network.

| Fixture | Behavior |
| --- | --- |
| [pdo-sqlite](fixtures/pdo-sqlite.phpt) | Roll back a unique constraint violation and reuse the statement |
| [sqlite-blob](fixtures/sqlite-blob.phpt) | Preserve NUL, non-UTF-8 data and SQL NULL |
| [xml-reader](fixtures/xml-reader.phpt) | Clear malformed XML errors and read namespaced text |
| [session-reopen](fixtures/session-reopen.phpt) | Abort an update and reopen binary data in a temporary working directory |
| [openssl-digest](fixtures/openssl-digest.phpt) | Handle an unknown digest and verify raw and hex SHA-256 |
| [mb-dynamic](fixtures/mb-dynamic.phpt) | Select a function from argv and recover from an invalid encoding |

Run from the repository root with the [driver prerequisites](../README.md).
The host profile uses PHP on PATH. The other two require the
[v2 SDK](https://nwidart.github.io/phpc/guides/executable/) in `PHPC_EMBED_RUNTIME` and use its PHP
for stock, run and VM as well as linking. Each invocation writes one raw
[private report](../README.md#runtime-identity-and-sharing-results).

~~~sh
cargo build --release --locked
export PHPC_COMPILER_REVISION=$(git rev-parse HEAD)
reports=$(mktemp -d)
for profile in host full auto; do
    python3 -B compatibility/extensions/check.py --profile "$profile" > "$reports/$profile.json" || exit 1
done
cargo test --locked --test extensions -- --nocapture
~~~

The offline gate runs the host profile. Exit 0 requires all six strict
matches and zero stock exits. A missing reference extension yields a
`SKIP` with its requirement in the raw report and no candidate execution.
Incomplete coverage or a mismatch returns 1. Setup, pin and report errors
return 2. A missing SDK prevents a linked run. The Rust tests print an
explicit skip when the SDK variable is absent.

In automatic mode the driver passes each PHPT's declared extension as an
explicit requirement. The checker verifies the actual linked selection,
including PDO for pdo_sqlite and DOM and libxml for XMLReader. Separate
[Rust tests](../../tests/extensions/embedded.rs) cover static discovery
without overrides and the dynamic call with and without mbstring. They
check a missing requirement on a fresh output and the existing-output
guard separately. The original executable must remain byte-identical and
run successfully after a retry to a new path and source removal.
