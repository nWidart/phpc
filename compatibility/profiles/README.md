# The 94 remaining language cases

The following results come from local builds before the PR.
These are the 45 PHP 8.3.38 and 49 PHP 8.4.29 cases that still lacked a
comparison after the [supplemental runs](../README.md#additional-coverage-profiles).
The two manifests pin each release, test path, SHA-256 and profile. A path
present on both releases counts twice. This is a supplemental local-path
exercise across different builds. Keep the original sweep denominator and
its host-specific skips intact.

## Local results

| Profile | Selected | Strict pass | Matching pack rejection | Different output matching PHPT | Skip | Unsupported |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 32-bit PHP | 64 | 64 | 0 | 0 | 0 | 0 |
| Linux 64-bit | 3 | 3 | 0 | 0 | 0 | 0 |
| Debug CLI | 6 | 4 | 2 | 0 | 0 | 0 |
| Stack defaults | 2 | 0 | 0 | 2 | 0 | 0 |
| CGI | 8 | 8 | 0 | 0 | 0 | 0 |
| Debugger | 2 | 1 | 0 | 1 | 0 | 0 |
| OPcache | 5 | 1 | 0 | 0 | 0 | 4 |
| Upstream skip conditions | 4 | 0 | 0 | 0 | 4 | 0 |
| **Total** | **94** | **81** | **2** | **3** | **4** | **4** |

PHP 8.3.38 had 39 strict passes and 8.4.29 had 42. Every strict pass
required the stock expectation and identical exits, stdout and stderr
in both run and VM execution. The five matching diagnostics or alternative
outputs retain strict FAIL status. No other failures occurred.

- Both debug builds reproduced the UTF-32LE conversion error in
  `multibyte_encoding_006`. Packing returned the exact stock failure.
- `stack_limit_010` prints process-specific stack addresses. All three
  processes agreed on Darwin arm64's expected stack size on both releases.
- PHP 8.4's `gh16041_001` showed one fewer recursive frame in the VM.
  Three stock-only repeats with and without file-cache OPcache also
  differed by one frame, each matching EXPECTF. The strict comparison
  preserves this difference.
- Both releases require Windows for `bug38579`. PHP 8.3 lacks the lazy
  objects needed for `gh19305-003`. Upstream unconditionally skips
  `stack_limit_014` as unreliable on 8.4.
- Both releases of `bug43450` and `class_constants_005` explicitly
  disable CLI OPcache. Stock and run passed with that setting. The VM
  needs OPcache to load packed bytes, so these rows have no VM result.

## Running one profile

Use a trusted, clean local php-src release with matching CLI, php-config,
tokenizer, OPcache, compiler and C headers. Build phpc on the host with
`cargo build --release --locked --offline`. Run from the repository root.
The driver selects only the named profile from the matching manifest and
checks the files before running any PHPT. Use a disposable sandbox with
network access disabled and bounded resources. The driver enforces a
90-second timeout per process group and runs one case at a time. It does
not provide a sandbox. The Linux allocator test explicitly permits
`memory_limit=-1` and sets its own address-space limit.

```sh
python3 -B compatibility/profiles/run.py int32 --php-src "$PHP_SRC" > 8.4.29.int32.json
python3 -B compatibility/profiles/run.py stack --php-src "$PHP_SRC" \
    --zend-test "$ZEND_TEST" > 8.4.29.stack.json
```

Change PATH for each build. Use `--phpc PATH` for a separate compiler.
Save a distinct report per release and profile. The profiles are
`int32`, `linux`, `debug`, `stack`, `skip`, `cgi`, `opcache` and
`phpdbg` (8.4 only). Supply a matching `--zend-test MODULE` for
`debug`, `stack` and 8.4's `skip`. The latter two use a regular release
CLI. Only `stack` enables `STACK_LIMIT_DEFAULTS_CHECK` itself. The
`skip` profile evaluates the real upstream conditions. It never removes
a SKIPIF. Use a clean environment without inherited CGI request variables.

```sh
python3 -B compatibility/profiles/check.py "$REPORTS"/*.json > combined.json
```

Use a directory containing just the 15 input reports. The checker rejects
missing, duplicated, misassigned and changed cases. Commands return 0
for all strict passes, 1 for a complete report with any other outcome
and 2 on input or preflight errors. The combined report includes each
case. Preserve individual reports for build fingerprints.

## Reproducing the builds

- CGI, debugger, stack, skip and OPcache used macOS arm64 with the
  corresponding Homebrew version on PATH. The debug runs used separate
  prefixes built from clean copies of the matching release tags. Run
  `./buildconf --force` for a Git source copy, then configure with
  `--prefix="$PREFIX" --disable-all --enable-debug --enable-cli --disable-cgi --disable-phpdbg --enable-opcache --disable-opcache-jit --enable-zend-test=shared --enable-tokenizer --without-pear`.
  Run `make` and `make install` into that private prefix before changing
  PATH. Verify that neither readline nor mbstring is built in.
- Linux used a local Debian Bookworm arm64 container with no network
  during testing. The 64-bit PHP builds used the same minimal flags,
  replacing debug and zend_test with `--enable-posix`. Configure with
  `CFLAGS="-O1 -g0 -fno-pie" LDFLAGS="-no-pie"` and pass
  `EXTRA_LDFLAGS_PROGRAM="-Wl,-O1 -no-pie"` to make and make install.
  Verify an EXEC ELF header, a low text mapping and a working
  `de_DE.UTF-8` locale. The upstream allocator test will skip a PIE build.
- The 32-bit runs used a native arm64 phpc orchestrating ARM hard-float
  PHP, its headers, OPcache and generated shared modules under QEMU user
  mode. Use the same minimal configure flags without debug, zend_test or
  POSIX, plus `--build=aarch64-linux-gnu --host=arm-linux-gnueabihf --disable-fiber-asm`,
  `CC=arm-linux-gnueabihf-gcc CFLAGS="-O1 -g0"`. Supply target libc,
  zlib and their headers. In a private bin directory, expose the matching
  php-config, point `cc` to the cross compiler and use a `php` script
  that runs `exec qemu-arm -L /usr/arm-linux-gnueabihf /path/to/arm/php "$@"`.
  The profile requires the target PHP to report `PHP_INT_SIZE == 4`.
  This covers the 32-bit PHP ABI, not a 32-bit Rust host or native hardware.

## SAPI boundaries

[The adapter](adapter.py) is limited to the pinned local tests and original
offline controls. The normal CLI parser still rejects web and debugger
sections. The adapter keeps tokenization on the CLI and runs fingerprint,
cache creation and execution under the same target SAPI. Setup files use
unique paths because OPcache timestamp checks are disabled. The CGI helper
performs a real request even during setup, since PHP registers additional
functions outside a request. Only setup headers are removed. Tests
compare full response bytes and check EXPECTHEADERS separately. The
request-parsing OOM case is a CLI script that launches its own CGI children.
Append-mode capture keeps all seven responses.

The debugger reads its script for source listings. After comparing the
original file, the runner repeats VM execution with a throwing first line
in the temporary copy. It requires the complete transcript to remain
identical. CGI and the shared-cache OPcache probe remove the temporary
application source before VM execution. The latter uses
`opcache.file_cache_only=0` for packing and execution because the optimizer
can fold INI reads. These adapters do not provide a production web server,
FastCGI worker lifecycle or a general debugger launcher.

Run `python3 -B compatibility/profiles/test_profiles.py` for offline
controls after building the release compiler. CGI and debugger controls
need matching executables on PATH. The upstream suite is always opt-in.
