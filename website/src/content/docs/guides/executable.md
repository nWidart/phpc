---
title: Build a CLI executable
description: Build one executable for a PHP CLI program with the embedded runtime on macOS or Linux, or with the macOS launcher.
---

Choose the embedded runtime on macOS or Linux to run without installing PHP on the destination. Build on a matching OS and CPU. Both options below run CLI programs only. For HTTP, [build a web executable](../web/#export-one-executable).

:::note
Commands that call `target/release/phpc` run from a clone of the repository. If you installed phpc, call `phpc` instead.
:::

## Embedded runtime

[Install the phpc SDK](../../getting-started/install/) and open a [phpc checkout](https://github.com/nWidart/phpc) for the example. Choose a fresh output name.

```sh
phpc compile examples/demo.php -o demo
PHPC_TRACE=1 ./demo
```

Expect two native calls and one fallback. Copy only the executable to a compatible host and repeat the test. Linux still requires compatible system libraries. Check [available extensions and system dependencies](#runtime-profile).

For an installed Composer project, [check the audit](../audit/) first. Replace the entry path below.

```sh
phpc standalone --embedded --composer /path/to/bin/console console
```

[Build an application](#build-an-application) covers explicit modules, template policies and PHP settings. You can also [store VM modules uncompressed](#choose-which-vm-modules-to-store-uncompressed), [limit the final file size](#limit-the-final-executable-size) and [select extensions per application](#select-extensions-per-application).

## Build an application

`phpc standalone --embedded` builds one Mach-O or ELF executable with the PHP CLI SAPI, Zend, OPcache, generated native functions, compiled VM modules and optional Composer resources. The program enters PHP in its own process. It needs no PHP installation, temporary launcher script, module files, extracted extensions or persistent runtime cache. PHP applications can still use the host filesystem and create their own state.

This is an opt-in toolchain for PHP **8.4.29 NTS**. The [existing launcher](#macos-launcher) remains available for applications that need the installed PHP extension set or a physical resource tree.

Use the phpc SDK binary or set `PHPC_EMBED_RUNTIME` to a [toolchain you build yourself](#build-the-toolchain-once). Use a new output filename. Application arguments, including strings such as `-r`, follow the executable name and pass unchanged to PHP.

```sh
target/release/phpc standalone --embedded examples/demo.php target/demo-linked
PHPC_TRACE=1 PHPC_VM_TRACE=1 target/demo-linked
target/release/phpc standalone --embedded app/main.php target/my-app lib/helper.php
target/release/phpc standalone --embedded --composer project/console.php target/my-command
target/my-command quote
```

Explicit builds require paths relative to the entry directory for each additional PHP or INC module. The entry and supplied modules can receive [native kernels and guarded cross-file calls](../../explanation/linked-calls/). Composer builds use the [strict source-free policy](../audit/), including automatic discovery, native application methods across files and PHP templates. Install dependencies before building. To include [precompiled Blade templates](https://github.com/nWidart/phpc/blob/main/examples/templates/README.md), use `--embedded --composer --policy /path/to/policy.json` before the entry and output. Discovery and build artifacts remain local. Keep secrets and writable framework state outside the packaged tree.

The CLI runs with `-n`. Optional build settings follow `--embedded` and any storage and extension options, for example `-d precision=5 -d zend.assertions=1`. Use canonical integers for `precision` and `serialize_precision` from -1 to 100 and `zend.assertions` from -1 to 1. For `memory_limit`, use positive decimal bytes up to 268435456 or whole MiB up to 256 with an M or m suffix, such as `-d memory_limit=16M`. A limit must also accommodate PHP startup and compilation. Both compilation and execution use these settings.

The linked CLI also accepts `0` or `1` for `zend.enable_gc`, `assert.exception`
and `zend.exception_ignore_args`. Set `zend.exception_string_param_max_len`
to a decimal integer from 0 to 1000000 to control the length of strings
shown in traces. For `error_reporting`, use a decimal mask from -1 to
2147483647. Expressions such as `E_ALL & ~E_NOTICE` are outside the profile.
The PHPT driver reports unsupported values before linking.

## Choose which VM modules to store uncompressed

By default, the builder compresses each VM image independently when it saves
space. Use `--raw-modules=TRACE` to skip compression for the modules named in
a trace. Use `--raw-modules` alone to store every VM image uncompressed.
Place either option immediately after `--embedded`, before `--auto-extensions`,
`-d` or `--composer`.

Capture a representative run of a trusted application with native tracing
off. Keep the trace and outputs outside the application tree. This example
keeps just the entry from the [inventory example](https://github.com/nWidart/phpc/blob/main/examples/inventory/main.php)
so that `stock.php` still uses the default storage policy.

```sh
out=$(mktemp -d)
app=examples/inventory/main.php
target/release/phpc standalone --embedded "$app" "$out/packed" stock.php
env -u PHPC_TRACE PHPC_VM_TRACE=1 "$out/packed" 2>"$out/modules.trace"
grep -Fx 'phpc_vm main.php' "$out/modules.trace" >"$out/entry.trace"
target/release/phpc standalone --embedded --raw-modules="$out/entry.trace" \
  "$app" "$out/selected" stock.php
"$out/selected"
```

To select every observed module, pass the clean trace directly. Each line
must be `phpc_vm ` followed by an exact module name relative to the virtual
root, up to 1,013 bytes. Without a budget, repeated names count once. The input
must be a nonempty regular file of at most 8 MiB and 100,000 lines, including
duplicates. Blank lines, application diagnostics, resources and unknown
names fail the build before it publishes an executable. If the inventory
changes, capture a new trace or omit the option to restore the default.

All modules remain available, including ones the traced run never loaded.
Resources stay read-only. Raw images contain compiled bytecode and can
expose string literals. The reader still copies and checks each image
before relocation. The executable needs neither the trace nor the original
source tree at launch.

## Limit the final executable size

Use `--binary-budget=BYTES` to spend spare space on uncompressed VM images.
The limit is the **total file size** in positive decimal bytes. It includes
the linked runtime, native code, extensions, VM images, resources, public
assets, linker padding and any signature generated during linking. Later
signing or other packaging steps can change the size.

For example, allow up to 64 KiB more than the packed inventory example above:

```sh
limit=$(( $(wc -c < "$out/packed") + 65536 ))
target/release/phpc standalone --embedded --binary-budget="$limit" \
  --raw-modules="$out/modules.trace" "$app" "$out/budgeted" stock.php
test "$(wc -c < "$out/budgeted")" -le "$limit"
"$out/budgeted"
```

Put `--binary-budget=BYTES` immediately after `--embedded`. The same options
work immediately after `build --web`. Keep both storage options together, in
either order, before extension options and settings. Without a trace, the
builder uses static priorities. With a trace, only observed modules compete
for space and repeated loads add weight. Keep the repetitions when combining
traces from representative runs. The builder rejects a budget combined with
bare `--raw-modules`, which forces every module to stay raw.

The builder links a compressed baseline first. If it already exceeds the
cap, the build reports its size and publishes nothing. Otherwise the builder
ranks candidates by weight times uncompressed bytes divided by extra
bytes required. It takes the highest ratios that fit and checks whether
one large module alone would save more estimated work. This heuristic
estimates bytes spared from decompression. Actual speed depends on the
workload. Images that could not be compressed already count toward the
baseline and stay raw.

The builder checks the linked file after each selection and can reduce the
allowance to account for linker overhead. It performs at most three extra
links, reusing compiled modules and resources. After two oversized links
it reserves up to 16 KiB (at most one eighth of the remaining allowance)
for alignment on the final attempt. If no selection fits, the
compressed baseline is used. The build prints the selected and candidate
counts and final byte size. All modules remain executable, including those
absent from training.

### Static priorities without training

For example, build a CLI application with a total limit of 32 MiB.

```sh
target/release/phpc standalone --embedded --binary-budget=33554432 \
  examples/inventory/main.php "$out/automatic" stock.php
```

With no trace, every compressible module competes for space. The builder
starts at the entry point with weight 64. Recognized literal includes,
Composer eager files and class declarations that require parents,
interfaces or traits carry their caller's weight. A named `new` or `::`
reference reduces it by a factor of four, to 16 for the first such hop and
4 for the second. Deeper or unmatched modules receive weight 1. The strongest
path wins, even with cycles. These weights are heuristics. For example, an
include inside a conditional may never run.

Explicit module lists use rooted includes within the supplied inventory.
Composer builds also use [class maps and PSR-4](../composer-reachability/).
Analysis reads tokens without running PHP application code. The separate
`--trust-laravel` step still boots the staged application to compile views.
A real trace replaces these estimates with observed counts. Prefer a trace
for applications that select classes or files dynamically.

## Select extensions per application

The default keeps all SDK extensions to preserve availability for dynamic programs. Place `--auto-extensions` after `--embedded` and any module storage option to generate a smaller PHP module table for each application. Optional repeated `--extension NAME` arguments follow it, before any `-d` or `--composer` arguments.

```sh
target/release/phpc standalone --embedded --auto-extensions examples/demo.php target/small-demo
target/release/phpc standalone --embedded --auto-extensions --extension pdo_sqlite \
  --composer project/console.php target/small-command
```

The [scanner](https://github.com/nWidart/phpc/blob/main/src/embedded/extensions.php) runs on the full build CLI without executing the application. It matches PHP symbols and simple literal names against the installed functions, constants and classes. It scans every selected module, including precompiled templates, and recognizes literal SQLite and MySQL PDO connection strings. Composer builds merge production `ext-*` requirements from the root and installed packages, respecting providers and replacements. A missing declared or manual requirement stops the build and identifies its origin. Composer version constraints still need to be verified during installation.

The base registry includes date, hash, JSON, PCRE, random, reflection, SPL and standard. Core, OPcache and phpc are intrinsic. Required extension dependencies are added recursively. The compiler preserves upstream registration order, links a matching build-time PHP producer, checks its loaded extensions and links the same registry into the final app. The linker can omit unreferenced objects. A smaller module count does not guarantee every underlying library can be removed.

This is conservative static selection. Names in dead code, vendor packages, strings or unrelated methods can retain extra extensions. Variable function names, generated code, environment-selected database drivers and external includes can require additional ones. Pin these explicitly or retain the default profile. The selection cannot install an extension absent from the SDK. It does not interpret `require-dev` as a production requirement. Use a production Composer installation.

## Build the toolchain once

For a prebuilt toolchain with both CLI and HTTP support, [install the phpc SDK](../sdk/).

Build natively on each target. Verified hosts are macOS arm64 and Debian 12 arm64 with glibc. The builder also accepts Linux x86-64, which still needs a verification run. The toolchain records its OS, architecture and PHP version. Existing macOS v1 installations still support the fixed profile. Rebuild in a new directory for the extension registry.

### macOS

Use Apple command line tools, Cargo, Python 3, Git, GNU autoconf, Bison, re2c, pkg-config, Homebrew OpenSSL 3 and Oniguruma under `/opt/homebrew`. Supply a trusted local php-src repository containing tag `php-8.4.29`, commit `7d70f887545452179c543abf44c97d643498f62d`. The [builder](https://github.com/nWidart/phpc/blob/main/experiments/embedded/build.py) exports that exact revision into a new directory and leaves the original checkout untouched. Choose a simple absolute path without spaces. Keep the installation in place because php-config uses absolute header paths.

```sh
cargo build --release --locked
python3 experiments/embedded/build.py /path/to/php-src target/php-embedded
export PHPC_EMBED_RUNTIME="$PWD/target/php-embedded/install"
"$PHPC_EMBED_RUNTIME/bin/php" -n -m
```

### Linux

Use a native Rust toolchain supporting edition 2024, Python 3.9+, Git and the same pinned php-src checkout. For Debian 12, install the following build dependencies and run the same builder in an unused directory.

```sh
apt-get install build-essential pkg-config autoconf bison re2c git python3 \
  libxml2-dev libonig-dev libssl-dev libsqlite3-dev zlib1g-dev
cargo build --release --locked
PHPC_JOBS=4 python3 experiments/embedded/build.py /path/to/php-src target/php-linux
export PHPC_EMBED_RUNTIME="$PWD/target/php-linux/install"
target/release/phpc standalone --embedded --auto-extensions examples/demo.php target/my-demo
ldd target/my-demo
env -i PATH= PHPC_TRACE=1 ./target/my-demo
```

To check a Linux demo in isolation, mount only the executable into a matching Debian container. A successful run traces the VM entry, two native calls and one overflow fallback.

```sh
docker run --rm --network none --read-only --user 65534:65534 \
  -v "$PWD/target/my-demo:/app:ro" -e PATH= -e PHPC_TRACE=1 \
  -e PHPC_VM_TRACE=1 debian:bookworm /app
```

For tests, put `$PHPC_EMBED_RUNTIME/bin` first on PATH and install Composer 2. Run `ldd` only on trusted output. The ELF includes PHP, OPcache, generated code and VM images, and relies on the target's dynamic loader and system libraries. The demo ran as an unprivileged user in a separate read-only Debian container with networking disabled. It needed libc, libm and zlib. The relocated Symfony CLI ran in a second Debian container with libxml2 and libonig5 installed, without PHP or Composer. Other selections may require libssl, libcrypto, libsqlite3 or their dependencies. Deploy to a compatible glibc userland. No musl or fully static build has been verified.

### Manual Linux x86-64 check

Run [Reviewed PHP on Linux x86-64](https://github.com/nWidart/phpc/blob/main/.github/workflows/embedded-linux.yml)
from the Actions tab on `main`. This job runs only on manual dispatch. The
[Debian builder](https://github.com/nWidart/phpc/blob/main/experiments/embedded/linux.Dockerfile) compiles the
locked release compiler, fetches the exact PHP commit from the SDK builder
and builds the SDK and demo offline. Both container images use pinned
multi-platform digests. The package repositories still supply build tools.

The clean Debian container receives only the demo, with an empty PATH,
read-only filesystem, unprivileged user and no network. Output and exit
status must match the SDK CLI. The trace must show the VM entry, both native
calls and the overflow fallback. A separate restricted container uses a
writable temporary filesystem for the [90 reviewed PHPTs](https://github.com/nWidart/phpc/blob/main/compatibility/upstream/README.md).
It receives no host mounts, credentials or network. The job checks the SDK
identity and requires 90 strict matches in each mode. Only the path-free
report is uploaded. A manual run on the native runner is needed to verify
x86-64 support.

### Runtime profile

The build produces a normal CLI and shared OPcache for generating bytecode, plus a static library for linking applications. The compiler selects that CLI and its php-config for embedded builds. The [available profile](https://github.com/nWidart/phpc/blob/main/experiments/embedded/configure.sh) includes mbstring, OpenSSL, XML, sessions, fileinfo, PDO and SQLite. Add `--web` to `build.py` for curl and PDO MySQL via mysqlnd. On Debian this also needs `libcurl4-openssl-dev` when building and `libcurl4` when running a curl application. Neither profile includes intl or GD. Review discovery warnings and test the code paths you need. The builder does not bundle external data such as CA stores or OpenSSL providers. Review licenses and distribution requirements before shipping any runtime.

## Runtime boundaries

These boundaries apply to the embedded runtime. For the launcher, see [Verification and limits](#verification-and-limits).

- Build-time staging uses a private directory. The linker puts a sorted path table and individually stored VM modules in the application. No application source files or build-time PHP executable are required at launch. This format offers no confidentiality. Strings, metadata and data resources remain inspectable.
- The [CLI adapter](https://github.com/nWidart/phpc/blob/main/src/embedded.c) supplies the virtual entry name and preserves the CLI streams, argument boundary, shutdown and exit semantics. PHP_BINARY names the application. It cannot serve as a general PHP interpreter for subprocesses. Process-title mutation is disabled.
- The private OPcache [reader](https://github.com/nWidart/phpc/blob/main/experiments/embedded/load.inc) selects one image by opened path, decompresses it when needed, checks lengths, alignment, magic, system ID and checksum, then uses upstream OPcache relocation and warning replay. Each load uses writable Zend request memory. There is no shared memory cache, JIT or zero-copy claim. Disk cache stores and invalidations are disabled. Trust the builder and executable. Internal checks detect damage and do not authenticate arbitrary bytecode.
- Virtual names start with `/__phpc__/`. Modules support inclusion, reflection and the [virtual filesystem subset](../audit/). Reading a module as source fails. Data resources support read-only memory streams, seeks and size checks. Real files outside the virtual namespace, dynamic includes and application writes remain possible. This is not a sandbox.
- System libraries remain dynamically linked. The application is tied to the build platform and PHP ABI. macOS tests ran on the build machine with access restrictions. Clean macOS installation, notarization, other architectures, Windows and full PHP parity remain open.

## Internal web worker

The [web adapter](https://github.com/nWidart/phpc/blob/main/src/embedded/web/web.c) is a private link target for a
dedicated PHP 8.4.29 NTS process. [Web builds](../web/#export-one-executable) link the
[Rust server](https://github.com/nWidart/phpc/blob/main/server/README.md) and its [worker bridge](https://github.com/nWidart/phpc/blob/main/server/src/site/bridge.rs).
The [test host](https://github.com/nWidart/phpc/blob/main/tests/fixtures/web/host.c) exercises the same
[callbacks](https://github.com/nWidart/phpc/blob/main/src/embedded/web/web.h) in isolation. The embedded CLI keeps
the CLI SAPI.

The [producer](https://github.com/nWidart/phpc/blob/main/src/embedded/web/producer.c) and worker share a
[SAPI profile](https://github.com/nWidart/phpc/blob/main/src/embedded/web/profile.h) and the same full or selected
extension registry. Both use the OPcache-supported name `cgi-fcgi`, so
`PHP_SAPI` reports that name. They register no CLI functions and implement
no FastCGI transport. The producer uses the SDK's disk cache to compile the
application. The worker uses the existing in-memory reader. Before calling
`ready`, it compares Zend's system ID and verifies the entry, index and
stored images against a build-time SHA-256 digest. The reader still checks
each image during loading.

The host calls `phpc_web_run` once and exits with its return code. For each
request it supplies validated HTTP metadata, ordered header pairs and a
body with transport framing removed. The host owns the input until completion
or failure. The target includes the raw query string and never selects a
file. The fixed entry's virtual directory is the document root. For example,
`public/index.php` has `SCRIPT_FILENAME=/__phpc__/public/index.php`,
`DOCUMENT_ROOT=/__phpc__/public` and `SCRIPT_NAME=/index.php`.
Repeated fields are joined in arrival order with a comma and space, or a
semicolon and space for cookies. PHP parses query parameters, cookies,
forms and uploads and owns output buffering and shutdown.

The adapter delivers the status, individual response headers (including
repeated cookies), binary chunks and finally PHP's exit status after request
shutdown. A callback failure stops the worker. A partial request startup,
an escaping Zend bailout or a failure to restore the hooks or working
directory terminates the process. A script exception or `exit` normally
finishes just that request. Hosts must never reenter PHP from a callback or
unwind across the C boundary. PHP request isolation leaves external files,
persistent connections and other application-managed state in scope for
later requests.

Run the callback tests with the v2 SDK and Composer 2. They exercise both
registries without a network connection and skip if `PHPC_EMBED_RUNTIME`
is unset.

```sh
export PATH="$PHPC_EMBED_RUNTIME/bin:$PATH"
cargo test --locked --bin phpc web_worker
```

## macOS launcher

Use the launcher if you need a physical file tree or shared extensions. For a single-process build with in-memory modules and resources, use the [embedded runtime](#embedded-runtime). The following instructions cover the extracting launcher.

The experimental standalone command produces one executable for the build machine's architecture. It embeds PHP CLI, OPcache, their linked non-system libraries, the generated extension and the selected compiled Zend modules. The app starts the included PHP runtime as a child process. No PHP, Composer, Rust, Homebrew or phpc command is needed on the target.

### Build and run

Install Rust, Apple command line tools and a trusted PHP installation with a matching PHP CLI, `php-config` and `opcache.so`. The macOS build uses rustc (edition 2024), cc, otool, install_name_tool and codesign. Use a new output filename. From the phpc checkout with phpc on PATH, run

```sh
phpc standalone examples/demo.php target/demo-mac
./target/demo-mac
```

First launch extracts PHP to a private cache. The application needs a writable temporary directory that permits execution. Review [cache behavior](#what-happens-at-launch) and runtime licenses before distribution.

From a clone, build phpc first.

```sh
cargo build --release --locked
target/release/phpc standalone examples/demo.php target/my-demo
PHPC_TRACE=1 ./target/my-demo add
```

For Composer applications, `phpc standalone --composer path/to/entry output` discovers dependencies and packages a physical tree of PHP sources and assets. Use `--composer-vm` to replace eligible vendor classes with compiled Zend modules or add [`--no-source`](../audit/) to require compiled application and autoload files too. See [Composer mode](../composer/) for native method selection, credential exclusions and its extra project cache. The remaining instructions describe explicit compiled VM modules.

For multiple VM modules, list each dependency relative to the entry script's directory.

```sh
target/release/phpc standalone path/to/main.php target/my-cli lib/math.php
./target/my-cli --flag "two words"
```

Only listed modules are embedded. The [virtual paths and autoloading rules](../bundles/#virtual-paths-and-autoloading) apply, including the need for explicit paths such as `__DIR__ . '/lib/math.php'`. See the [Composer example](https://github.com/nWidart/phpc/blob/main/examples/composer/README.md) for a class map. Only eligible functions in the entry script receive native kernels.

### What happens at launch

The build follows the Mach-O dependency graph and rewrites load commands on private copies. Apple system libraries remain external. Each staged binary is ad hoc signed. The compiler builds the VM cache with the relocated runtime. It uses macOS zlib to compress each runtime file and application file independently, keeping files smaller than 256 bytes or larger than 4 GiB minus one byte and any file that would grow in raw form. The native extension and the Composer VM index stay raw. The compiler stores VM modules as independently compressed records inside one archive. The generated launcher links to system zlib and uses CommonCrypto for SHA-256. No external extraction tool is needed.

Extracted runtime files and application resources retain their original bytes. The Composer VM archive stays compressed on disk. A request for a missing OPcache file expands just that record. Its stored size and exact output size come from the verified index. An invalid stream or a length mismatch stops loading.

Under the user's temporary directory, the application keeps two private caches named `phpc-runtime-<digest>` and `phpc-native-<digest>`. The first holds the runtime and libraries, the second the application's native extension. Each launch checks ownership, permissions, file types, directory entries, lengths and contents. Raw files are compared byte for byte. Compressed payloads have SHA-256 digests of the original 256 KiB blocks embedded in the launcher. Every block, including the final partial block, is checked on extraction and on reuse. A warmed OPcache file is checked against the corresponding embedded block hashes. Verification reads the entire cache and uses a 256 KiB buffer per file worker. No timestamps or mutable cache manifest are trusted. A damaged or unexpected cache causes a fresh private extraction for that launch. The app leaves the suspect directory alone. Removing these caches while the application is stopped forces a fresh extraction. Use a private TMPDIR when testing isolated starts.

When multiple processes find a missing runtime, project or extension cache, one launcher creates a private sibling directory ending in `.installing` and publishes its completed tree by rename. Other launchers wait up to three seconds for that tree, then fall back to independent extraction. Each still checks all metadata and bytes before reuse. An untrusted marker, including a symlink, never authorizes reuse. A crash can leave an empty marker behind. It has no effect while the cache exists. Set `PHPC_CACHE_TRACE=1` to see which trees were published, verified or used privately. See [concurrent startup measurements](../../benchmarks/reports/laravel-lifecycle/).

Explicit VM builds stage all listed modules in a separate private directory and remove that directory on normal exit. Composer VM builds reuse a private `phpc-modules-<digest>` cache. The launcher tries to lock it through child exit and verifies all existing entries against the embedded index and block digests. The PHP child adds missing modules only when requested. A busy, damaged or unexpected module cache triggers private staging for that invocation. Forced termination can leave scratch directories behind. You can delete the cache when the application is stopped. The launcher passes through arguments, working directory, standard streams and exit codes. The PHP process checks the Zend system ID before entering the application. When MIBS is unset, the launcher sets it to an empty string so Net-SNMP skips the build machine's default MIB list. Supply your own SNMP data and configuration if needed.

Runtime, project and module checks can overlap. Large projects use up to four file workers after checking the directory tree. All checks finish before PHP starts. Set `PHPC_STARTUP_TRACE=1` to see three consecutive intervals in microseconds.

- `runtime_us` runs from launcher setup until the runtime and native extension are ready.
- `application_us` counts the remaining time until spawning PHP. Add this to `runtime_us` to compare total preparation across versions. The individual fields no longer isolate runtime and application verification.
- `child_us` covers the child process including framework boot, module staging, the workload and PHP shutdown.

These intervals exclude final scratch cleanup and process creation of the launcher itself. See the [matched archive comparison](../../benchmarks/reports/compact/).

### Verification and limits

- Verified locally on macOS arm64 with single-architecture PHP 8.4.29 and 8.3.38 NTS. The integration test moves the executable, deletes the source tree, clears PATH and denies reads from /opt/homebrew and /usr/local with sandbox-exec. It checks include resolution, native dispatch, overflow fallback, arguments, working directory, nonzero exit, cache damage and no overwrite. A separate local Composer run also denied access to the repository.
- This is local isolation evidence. A separate clean Mac, older OS versions, universal Mach-O binaries and public distribution have not been verified. The launcher and runtime have local signatures only. Distribution signing, notarization and third-party notices remain open.
- Optional dynamically loaded plugins, external data files, certificates, application assets and writable state are outside the dependency scan. Embedded bytecode can reveal literals. Use trusted inputs and keep secrets outside the executable.
- The [startup benchmark](../../benchmarks/reports/results/#standalone-startup) separates extraction from repeated launches. The current general-purpose PHP distribution brings many libraries. A smaller runtime is a priority for reducing first-launch cost.

## Verification

These commands check the embedded runtime. For the launcher, see [Verification and limits](#verification-and-limits).

```sh
cargo test --locked --test embedded --test embedded_storage --test source_free --test extensions --test virtual_glob
python3 -B compatibility/phpt.py --embedded --auto-extensions --jobs 2
python3 -B compatibility/upstream/run.py --php-src /path/to/php-src --auto-extensions
```

Set PHPC_EMBED_RUNTIME first. The Rust integration tests skip the linked cases when it is absent. The [CLI test](https://github.com/nWidart/phpc/blob/main/tests/embedded.rs) deletes the sources, moves the app, checks its PID, arguments, streams, shutdown, exit 23, included paths and native overflow replay. A copy with damaged VM bytes (re-signed locally on macOS) must fail before its entry runs. The [Composer cases](https://github.com/nWidart/phpc/blob/main/tests/source_free.rs) cover PSR-4 autoloading, reflection, resource policy, SQLite, binary resources and empty caches.

In the earlier verification with automatic extension selection, all 28 then-bundled cases and all [84 reviewed upstream PHPTs](https://github.com/nWidart/phpc/blob/main/compatibility/upstream/README.md) passed on both macOS arm64 and Debian 12 arm64 with PHP 8.4.29. Each case matched stock PHP in the original-file, explicit VM and embedded runs. There were no skips or unsupported cases in this selection. In a separate macOS sandbox, the moved demo, Symfony Console quote and Laravel JSON and Blade responses matched stock PHP. The profile denied forks and reads from Homebrew, the original project and private toolchain. Writes were denied except to external Laravel state. Symfony compiled 429 modules. Laravel compiled 6,225 modules including 80 views, with 424 resources. Both native application methods traced ten times for ten requests in each Laravel format.

## Earlier fixed-profile macOS startup measurement

Build the same prepared Laravel HTTP fixture twice with the same template policy, once through `standalone --composer-vm --no-source` and once through `standalone --embedded --composer`. Then run the [paired driver](https://github.com/nWidart/phpc/blob/main/experiments/embedded/measure.py).

```sh
python3 -B experiments/embedded/measure.py target/launcher target/linked > target/launch.json
```

Each sample starts a new process for one in-process HTTP request. The driver validates output, native dispatch and a framework VM load, separates the first launch, alternates launch order and checks every timed exit and stream. Each executable reuses its own application state and private temporary directory. OS caches remain warm. This measures the complete runtime configurations, including different extension profiles, and cannot isolate one optimization or predict persistent worker throughput.

On one 16-logical-CPU Mac, 20 paired rounds per format completed with zero failures. One-minute load averages at the endpoints were 46.6 and 44.6. Times are milliseconds. The first JSON runs with new cache directories took 2,085 and 87 ms respectively, one observation each. Blade inherited the JSON caches.

| Request | Runtime | Median | p95 | Maximum |
| --- | --- | ---: | ---: | ---: |
| JSON | Existing launcher | 108.00 | 112.26 | 112.73 |
| JSON | Embedded | 35.00 | 37.64 | 39.90 |
| Blade | Existing launcher | 111.65 | 116.45 | 116.62 |
| Blade | Embedded | 35.82 | 37.25 | 39.93 |

The embedded executable occupied 50,500,264 bytes and left its runtime cache empty. The launcher occupied 42,475,392 bytes and retained 90,800,528 bytes in its temporary cache. Application state is excluded from both cache totals.
