---
title: How single-file executables work
description: What an embedded executable contains, where its boundaries are, how the web worker and the macOS launcher start PHP, and what was verified.
---

phpc has two ways to put a PHP program in one file. The embedded runtime links PHP into the executable and loads compiled modules from memory. The older macOS launcher extracts a PHP runtime to a cache and starts it as a child process. To build either one, follow [Build a CLI executable](../../guides/executable/).

## What the embedded executable contains

`phpc standalone --embedded` builds one Mach-O or ELF executable with the PHP CLI SAPI, Zend, OPcache, generated native functions, compiled VM modules and optional Composer resources. The program enters PHP in its own process. It needs no PHP installation, temporary launcher script, module files, extracted extensions or persistent runtime cache. PHP applications can still use the host filesystem and create their own state.

This is an opt-in toolchain for PHP **8.4.29 NTS**. The [existing launcher](#the-macos-launcher) remains available for applications that need the installed PHP extension set or a physical resource tree.

## Runtime boundaries

These boundaries apply to the embedded runtime. For the launcher, see [Verification and limits](#verification-and-limits).

- Build-time staging uses a private directory. The linker puts a sorted path table and individually stored VM modules in the application. No application source files or build-time PHP executable are required at launch. This format offers no confidentiality. Strings, metadata and data resources remain inspectable.
- The [CLI adapter](https://github.com/nWidart/phpc/blob/main/src/embedded.c) supplies the virtual entry name and preserves the CLI streams, argument boundary, shutdown and exit semantics. PHP_BINARY names the application. It cannot serve as a general PHP interpreter for subprocesses. Process-title mutation is disabled.
- The private OPcache [reader](https://github.com/nWidart/phpc/blob/main/experiments/embedded/load.inc) selects one image by opened path, decompresses it when needed, checks lengths, alignment, magic, system ID and checksum, then uses upstream OPcache relocation and warning replay. Each load uses writable Zend request memory. There is no shared memory cache, JIT or zero-copy claim. Disk cache stores and invalidations are disabled. Trust the builder and executable. Internal checks detect damage and do not authenticate arbitrary bytecode.
- Virtual names start with `/__phpc__/`. Modules support inclusion, reflection and the [virtual filesystem subset](../../guides/audit/). Reading a module as source fails. Data resources support read-only memory streams, seeks and size checks. Real files outside the virtual namespace, dynamic includes and application writes remain possible. This is not a sandbox.
- System libraries remain dynamically linked. The application is tied to the build platform and PHP ABI. macOS tests ran on the build machine with access restrictions. Clean macOS installation, notarization, other architectures, Windows and full PHP parity remain open.

## Internal web worker

The [web adapter](https://github.com/nWidart/phpc/blob/main/src/embedded/web/web.c) is a private link target for a
dedicated PHP 8.4.29 NTS process. [Web builds](../../guides/web/#export-one-executable) link the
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

The toolchain guide lists the [callback tests](../../guides/toolchain/#run-the-web-worker-tests).

## The macOS launcher

`phpc standalone` without `--embedded` [builds the launcher](../../guides/executable/#macos-launcher).

### What happens at launch

The build follows the Mach-O dependency graph and rewrites load commands on private copies. Apple system libraries remain external. Each staged binary is ad hoc signed. The compiler builds the VM cache with the relocated runtime. It uses macOS zlib to compress each runtime file and application file independently, keeping files smaller than 256 bytes or larger than 4 GiB minus one byte and any file that would grow in raw form. The native extension and the Composer VM index stay raw. The compiler stores VM modules as independently compressed records inside one archive. The generated launcher links to system zlib and uses CommonCrypto for SHA-256. No external extraction tool is needed.

Extracted runtime files and application resources retain their original bytes. The Composer VM archive stays compressed on disk. A request for a missing OPcache file expands just that record. Its stored size and exact output size come from the verified index. An invalid stream or a length mismatch stops loading.

Under the user's temporary directory, the application keeps two private caches named `phpc-runtime-<digest>` and `phpc-native-<digest>`. The first holds the runtime and libraries, the second the application's native extension. Each launch checks ownership, permissions, file types, directory entries and lengths. Raw files are compared byte for byte. Compressed payloads have SHA-256 digests of the original 256 KiB blocks embedded in the launcher. Every block, including the final partial block, is checked on extraction and again by the first launch that reuses the cache. A warmed OPcache file is checked against the corresponding embedded block hashes. A full check uses a 256 KiB buffer per file worker. A damaged or unexpected cache causes a fresh private extraction for that launch. The app leaves the suspect directory alone. Removing these caches while the application is stopped forces a fresh extraction. Use a private TMPDIR when testing isolated starts.

After a launch has read and checked a cache in full, it writes a private `<cache>.seal` file beside it. The seal lists each checked file and directory with its device, inode, size and status change time (`ctime`). A later launch still checks the metadata of every listed path. It skips reading a file whose stamp is unchanged and skips counting the entries of an unchanged directory. Any other file is read and checked in full again. The kernel sets `ctime` to the current time whenever a file's contents, length, mode, owner, links or extended attributes change, and whenever a directory gains, loses or renames an entry. Restoring the modification time does not reset it. Only root can choose a `ctime`, by setting the system clock back. A seal that is missing, unreadable, not private to the owner or malformed is ignored and leads to a full check. The seal only skips rereading files that have not changed since a full check. It never allows changed bytes. Two cases are no longer detected on reuse: corruption below the file system that changes no metadata, and a change by root that also sets the clock back. Like the cache itself, the seal is writable by its owner, so neither protects the cache from processes running as that user. Delete a seal to force one full check.

When multiple processes find a missing runtime, project or extension cache, one launcher creates a private sibling directory ending in `.installing` and publishes its completed tree by rename. Other launchers wait up to three seconds for that tree, then fall back to independent extraction. Each still checks all metadata and bytes before reuse. An untrusted marker, including a symlink, never authorizes reuse. A crash can leave an empty marker behind. It has no effect while the cache exists. Set `PHPC_CACHE_TRACE=1` to see which trees were published, verified or used privately. See [concurrent startup measurements](../../benchmarks/reports/laravel-lifecycle/).

Explicit VM builds stage all listed modules in a separate private directory and remove that directory on normal exit. Composer VM builds reuse a private `phpc-modules-<digest>` cache. The launcher tries to lock it through child exit and verifies all existing entries against the embedded index and block digests. Its seal also records every directory. If the root and every sealed directory are unchanged, the tree has gained no entries, so the launcher checks only the sealed stamps. Otherwise it walks the whole tree again. The PHP child adds missing modules only when requested. A busy, damaged or unexpected module cache triggers private staging for that invocation. Forced termination can leave scratch directories behind. You can delete the cache when the application is stopped. The launcher passes through arguments, working directory, standard streams and exit codes. The PHP process checks the Zend system ID before entering the application. When MIBS is unset, the launcher sets it to an empty string so Net-SNMP skips the build machine's default MIB list. Supply your own SNMP data and configuration if needed.

Runtime, project and module checks can overlap. Large projects use up to four workers to check the directory tree, then up to four file workers. All checks finish before PHP starts. Set `PHPC_STARTUP_TRACE=1` to see three consecutive intervals in microseconds.

- `runtime_us` runs from launcher setup until the runtime and native extension are ready.
- `application_us` counts the remaining time until spawning PHP. Add this to `runtime_us` to compare total preparation across versions. The individual fields no longer isolate runtime and application verification.
- `child_us` covers the child process including framework boot, module staging, the workload and PHP shutdown.

These intervals exclude final scratch cleanup and process creation of the launcher itself. See the [matched archive comparison](../../benchmarks/reports/compact/).

### Verification and limits

- Verified locally on macOS arm64 with single-architecture PHP 8.4.29 and 8.3.38 NTS. The integration test moves the executable, deletes the source tree, clears PATH and denies reads from /opt/homebrew and /usr/local with sandbox-exec. It checks include resolution, native dispatch, overflow fallback, arguments, working directory, nonzero exit, cache damage and no overwrite. A separate local Composer run also denied access to the repository.
- This is local isolation evidence. A separate clean Mac, older OS versions, universal Mach-O binaries and public distribution have not been verified. The launcher and runtime have local signatures only. Distribution signing, notarization and third-party notices remain open.
- Optional dynamically loaded plugins, external data files, certificates, application assets and writable state are outside the dependency scan. Embedded bytecode can reveal literals. Use trusted inputs and keep secrets outside the executable.
- The [startup benchmark](../../benchmarks/reports/results/#standalone-startup) separates extraction from repeated launches. The current general-purpose PHP distribution brings many libraries. A smaller runtime is a priority for reducing first-launch cost.

## Verification results

In the earlier verification with automatic extension selection, all 28 then-bundled cases and all [84 reviewed upstream PHPTs](https://github.com/nWidart/phpc/blob/main/compatibility/upstream/README.md) passed on both macOS arm64 and Debian 12 arm64 with PHP 8.4.29. Each case matched stock PHP in the original-file, explicit VM and embedded runs. There were no skips or unsupported cases in this selection. In a separate macOS sandbox, the moved demo, Symfony Console quote and Laravel JSON and Blade responses matched stock PHP. The profile denied forks and reads from Homebrew, the original project and private toolchain. Writes were denied except to external Laravel state. Symfony compiled 429 modules. Laravel compiled 6,225 modules including 80 views, with 424 resources. Both native application methods traced ten times for ten requests in each Laravel format.

The toolchain guide lists the [test commands](../../guides/toolchain/#run-the-embedded-tests).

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
