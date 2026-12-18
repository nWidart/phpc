# In-process standalone PHP on macOS arm64

`phpc standalone --embedded` builds one Mach-O with the PHP CLI SAPI, Zend, OPcache, generated native functions, compiled VM modules and optional Composer resources. The program enters PHP in its own process. It needs no PHP installation, temporary launcher script, module files, extracted extensions or persistent runtime cache. PHP applications can still use the host filesystem and create their own state.

This is an opt-in toolchain for PHP **8.4.29 NTS**. The [existing launcher](standalone.md) remains available for applications that need the installed PHP extension set or a physical resource tree.

## Build the toolchain once

Use Apple command line tools, Cargo, Python 3, Git, GNU autoconf, Bison, re2c, pkg-config, Homebrew OpenSSL 3 and Oniguruma under `/opt/homebrew`. Supply a trusted local php-src repository containing tag `php-8.4.29`, commit `7d70f887545452179c543abf44c97d643498f62d`. The [builder](../experiments/embedded/build.py) exports that exact revision into a new directory and leaves the original checkout untouched. Choose a simple absolute path without spaces. Keep the installation in place because php-config uses absolute header paths.

~~~sh
cargo build --release --locked
python3 experiments/embedded/build.py /path/to/php-src target/php-embedded
export PHPC_EMBED_RUNTIME="$PWD/target/php-embedded/install"
"$PHPC_EMBED_RUNTIME/bin/php" -n -m
~~~

The build produces a normal CLI and shared OPcache for generating bytecode, plus a static library for linking applications. The compiler selects that CLI and its php-config for embedded builds. The [fixed profile](../experiments/embedded/configure.sh) includes mbstring, OpenSSL, XML, sessions, fileinfo, PDO and SQLite. Other extensions such as curl, intl, GD and MySQL are absent. Review discovery warnings and test the code paths you need. The builder does not infer a minimal extension set or bundle external data such as CA stores or OpenSSL providers. Review licenses and distribution requirements before shipping any runtime.

## Build an application

Use a new output filename. Application arguments, including strings such as `-r`, follow the executable name and pass unchanged to PHP.

~~~sh
target/release/phpc standalone --embedded examples/demo.php target/demo-linked
PHPC_TRACE=1 PHPC_VM_TRACE=1 target/demo-linked
target/release/phpc standalone --embedded app/main.php target/my-app lib/helper.php
target/release/phpc standalone --embedded --composer project/console.php target/my-command
target/my-command quote
~~~

Explicit builds require paths relative to the entry directory for each additional PHP or INC module. Only the entry receives native kernels. Composer builds use the [strict source-free policy](source-free.md), including automatic discovery, native application methods across files and PHP templates. Install dependencies before building. To include [precompiled Blade templates](../examples/templates/README.md), use `--embedded --composer --policy /path/to/policy.json` before the entry and output. Discovery and build artifacts remain local. Keep secrets and writable framework state outside the packaged tree.

The CLI runs with `-n`. Optional build settings go immediately after `--embedded`, for example `-d precision=5 -d zend.assertions=1`. Only canonical integers for `precision` and `serialize_precision` from -1 to 100 and `zend.assertions` from -1 to 1 are accepted. Both compilation and execution use them.

## Runtime boundaries

- Build-time staging uses a private directory. The linker puts a sorted path table and independently compressed modules in the application. No application source files or build-time PHP executable are required at launch. This format offers no confidentiality. Strings, metadata and data resources remain inspectable.
- The [CLI adapter](../src/embedded.c) supplies the virtual entry name and preserves the CLI streams, argument boundary, shutdown and exit semantics. PHP_BINARY names the application. It cannot serve as a general PHP interpreter for subprocesses. Process-title mutation is disabled.
- The private OPcache [reader](../experiments/embedded/load.inc) selects one image by opened path, decompresses it on demand, checks lengths, alignment, magic, system ID and checksum, then uses upstream OPcache relocation and warning replay. Each load uses writable Zend request memory. There is no shared memory cache, JIT or zero-copy claim. Disk cache stores and invalidations are disabled. Trust the builder and executable. Internal checks detect damage and do not authenticate arbitrary bytecode.
- Virtual names start with `/__phpc__/`. Modules support inclusion, reflection and the [virtual filesystem subset](source-free.md). Reading a module as source fails. Data resources support read-only memory streams, seeks and size checks. Real files outside the virtual namespace, dynamic includes and application writes remain possible. This is not a sandbox.
- macOS system libraries remain dynamically linked. The application is tied to the build platform and PHP ABI. Tests ran on the build Mac with access restrictions. Clean-machine installation, notarization, other architectures, Linux, Windows and full PHP parity remain open.

## Verification

~~~sh
cargo test --locked --test embedded --test source_free
python3 -B compatibility/phpt.py --embedded --jobs 3
~~~

Set PHPC_EMBED_RUNTIME first. The Rust integration tests skip the linked cases when it is absent. The [CLI test](../tests/embedded.rs) deletes the sources, moves the app, checks its PID, arguments, streams, shutdown, exit 23, included paths and native overflow replay. A locally re-signed copy with damaged VM bytes must fail before its entry runs. The [Composer cases](../tests/source_free.rs) cover PSR-4 autoloading, reflection, resource policy, SQLite, binary resources and empty caches.

All 28 bundled PHPT cases passed on PHP 8.4.29 in the original-file, explicit VM and embedded runs. In a separate macOS sandbox, the moved demo, Symfony Console quote and Laravel JSON and Blade responses matched stock PHP. The profile denied forks and reads from Homebrew, the original project and private toolchain. Writes were denied except to external Laravel state. Symfony compiled 429 modules. Laravel compiled 6,225 modules including 80 views, with 424 resources. Both native application methods traced ten times for ten requests in each Laravel format.

## Startup measurement

Build the same prepared Laravel HTTP fixture twice with the same template policy, once through `standalone --composer-vm --no-source` and once through `standalone --embedded --composer`. Then run the [paired driver](../experiments/embedded/measure.py).

~~~sh
python3 -B experiments/embedded/measure.py target/launcher target/linked > target/launch.json
~~~

Each sample starts a new process for one in-process HTTP request. The driver validates output, native dispatch and a framework VM load, separates the first launch, alternates launch order and checks every timed exit and stream. Each executable reuses its own application state and private temporary directory. OS caches remain warm. This measures the complete runtime configurations, including different extension profiles, and cannot isolate one optimization or predict persistent worker throughput.

On one 16-logical-CPU Mac, 20 paired rounds per format completed with zero failures. One-minute load averages at the endpoints were 46.6 and 44.6. Times are milliseconds. The first JSON runs with new cache directories took 2,085 and 87 ms respectively, one observation each. Blade inherited the JSON caches.

| Request | Runtime | Median | p95 | Maximum |
| --- | --- | ---: | ---: | ---: |
| JSON | Existing launcher | 108.00 | 112.26 | 112.73 |
| JSON | Embedded | 35.00 | 37.64 | 39.90 |
| Blade | Existing launcher | 111.65 | 116.45 | 116.62 |
| Blade | Embedded | 35.82 | 37.25 | 39.93 |

The embedded executable occupied 50,500,264 bytes and left its runtime cache empty. The launcher occupied 42,475,392 bytes and retained 90,800,528 bytes in its temporary cache. Application state is excluded from both cache totals.
