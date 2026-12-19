---
title: Pack Zend bytecode
description: Pack a PHP script and its modules into an experimental compiled bundle and run it with phpc exec.
---

Compiled bundles are experimental. Use a bundle when the destination already has phpc, the same PHP CLI build and a shared OPcache module. Only run trusted bundles.

A bundle holds native kernels and Zend opcodes for a specific local PHP build. Use the same CLI toolchain that built it.

For automatic dependency discovery, filesystem reads and Blade views, see [Composer builds](../composer/). The [strict Composer option](../audit/) also supports compiled application and autoload files. This page covers the separate compiled VM format.

## Check OPcache

The current loader targets a Unix PHP CLI with OPcache available through `-n -d zend_extension=opcache` and an `opcache.so` file in the extension directory.

```sh
php -n -d zend_extension=opcache -m
```

Look for Zend OPcache. Confirm that the PHP extension directory contains `opcache.so`.

## Pack and run

From the [phpc checkout](https://github.com/nWidart/phpc), choose a new directory and run

```sh
phpc pack examples/demo.php demo.vm
PHPC_TRACE=1 phpc exec demo.vm add
```

Look for `Direct call: 42` and `Dynamic call: 13`. For your own script, list each extra module relative to the entry directory after the output path.

```sh
phpc pack path/to/main.php app.vm lib/math.php lib/messages.php
phpc exec app.vm --flag "two words"
```

The output directory must be new. The entry must end in `.php`. Explicit dependencies may end in `.php` or `.inc`. The packer accepts ASCII letters, digits, dot, underscore, hyphen and slash in relative filenames. It rejects parent traversal and duplicate modules. The default bytecode-only format omits [compiler payloads](#compiler-payloads) and refuses files unless their code provably cannot read them. It compiles each file in a fresh CLI process without executing application statements.

The default bytecode-only format supports [native kernels and guarded calls across modules](../../explanation/linked-calls/). Local and file-backed bundles compile native kernels only for the entry.

## Choose the files to distribute

The default uses virtual paths under `/__phpc__`. Add `--local` after `pack` to keep the original paths, or `--files` to move readable PHP sources and selected assets with the bundle. See [Runtime checks](#runtime-checks) for the integrity checks.

| Pack option | Script identity | Contents | Moving the output |
|---|---|---|---|
| Default | `/__phpc__` | Native extension and bytecode | Virtual paths stay fixed |
| `--local` | Original directory | Native extension and bytecode | Still reads data at the original location |
| `--files` | Bundle's `files/` directory | Native extension, bytecode, PHP source and selected resources | Reads and writes follow the moved tree |

### Move an application with its resources

Use `--files` when an application needs real PHP filesystem behavior after distribution. **This option distributes readable source**, including embedded compiler payloads. List code modules by relative name and repeat `--asset` for each additional file. All paths are relative to the entry's parent. For example, an entry can use `require_once __DIR__ . '/lib/math.php'` and `parse_ini_file(__DIR__ . '/data/settings.ini')`.

```sh
phpc pack --files path/to/main.php app.vm lib/math.php --asset data/settings.ini
mv app.vm deployed.vm
phpc exec deployed.vm
```

The bundle includes the original bytes under `files/` and an additional compiler-generated entry in `entry.vm.php`. It includes no other input files. Keep secrets outside the tree. Inputs must be regular files. Symlinks within the source tree, duplicate names, absolute paths and dot segments are rejected. Assets may use spaces in addition to the module filename characters. List each file separately. Directory discovery is outside this mode.

PHP sees real paths for `__FILE__`, `__DIR__`, reflection, INI reads, resource streams, directory scans and included files. New files created under `__DIR__` persist there and move with the directory. The caller's working directory stays unchanged. Use `__DIR__` for bundle-relative access. The caller's include path and working directory can affect bare includes. All explicitly packaged inputs are checksummed, so editing one requires repacking. Place writable state in separate files. Protect the bundle from untrusted writers, especially when using dynamic includes.

Format 3 records the initial output path because OPcache uses absolute keys. At that location the launcher stages the packaged bytecode directly. After a move it verifies the extension, all input files, the rewritten entry and the packaged bytecode, then uses the embedded compiler helper to rebuild Zend bytecode under the new paths in a private cache on **each launch**. It uses the original native library without invoking a C compiler or reading the build tree. This adds startup work. The original source directory is never a fallback for missing files. Both file-backed formats let Zend handle non-UTF-8 input without rewriting it.

## Virtual paths and autoloading

The default bundle sees `/__phpc__/main.php` as its filename and first argument. Use `require __DIR__ . '/lib/math.php';` for a bundled module. The loader normalizes dot segments under `/__phpc__/` and preserves include-once identity. A private launcher file satisfies the CLI's initial open. Zend compiles the virtual entry as the primary script so there is no extra require frame in backtraces.

The [virtual path index](../audit/#logical-paths) supports file checks, directory iteration and sibling module lookup. PHP source reads, arbitrary resources and writable paths still require physical files. No dependency scanner, assets or writable state are bundled. Never package secrets. Bytecode can contain string literals.

### Compiler payloads

PHP stops compiling a file at `__halt_compiler()` and leaves the remaining bytes as data. The default format, standalone builds and strict Composer builds never include those bytes, so they never run, even if they look like PHP.

A file with a halt packs only when the code before the halt provably cannot read the payload. That code may contain only namespace declarations, blocks, inline HTML, comments and `echo` or `print` of literal strings and numbers. Any other construct is refused, including names, constants, variables, calls, includes and magic constants such as `__FILE__`. The diagnostic names the file and the first unproven token. The check ignores the bytes after the halt. A payload containing `__FILE__` or a Phar stub does not affect it, and neither does literal text such as `"pharmacy"`. Use `--local` to read the payload from the original file, or `--files` to distribute it with readable source.

Accepted code cannot name `__COMPILER_HALT_OFFSET__`, so the omitted payload and its offset are not observable from that file. Another module that reads the file's source fails like any other source read under a virtual path.

A halt inside a block or a bracketed namespace is a compile error. The packer reports the stock diagnostic and creates no bundle.

INI parsing uses PHP's normal file loader. A virtual path has no readable source behind it. Keep INI files and other data on disk and pass a physical path. Repack existing bundles and rebuild standalone binaries to pick up changes to the embedded loader.

## Keep the original paths

For applications that read their own source, use sibling resources or write next to the script, build a **local** directory bundle.

```sh
phpc pack --local path/to/main.php app.local.vm lib/math.php
phpc exec app.local.vm
```

This records the canonical source directory in the manifest and in the OPcache keys. The entry and registered modules still execute compiled bytecode. PHP sees their original filenames in `__FILE__`, `__DIR__`, reflection, stack traces and CLI metadata. A direct read of `__FILE__` sees the current file on disk. INI reads, writes and other filesystem operations use ordinary PHP permissions. This mode also allows `__halt_compiler()` because PHP can read the original payload from disk. The compiler leaves those files unmodified.

Keep the original tree in place, including the entry if the application reads it. Data and unlisted scripts are outside the bundle and its checksum checks. Use absolute paths based on `__DIR__` for packed includes. Bare includes still depend on PHP resolving them on disk. Repack after changing code. Moving a local bundle does not change its recorded paths or redirect writes. Only run one against a trusted tree.

Local and file-backed roots accept the same ASCII characters as module names plus spaces. The root must be a directory below `/` and outside `/__phpc__`. The entry cannot be a symlink and dependency paths must resolve to their declared locations. Each module in a file-backed mode adds a PHP CLI argument, so the system argument limit applies. Local bundles use manifest format 2. The default format 1 and standalone builds retain the virtual root and need no source tree.

## Object lifetime

The cache compiler disables OPcache's dead-code elimination pass by default.
That pass can release a local array and destroy its objects before a fiber
suspends. The stock CLI keeps the array until the function returns. An explicit
`opcache.optimization_level` setting takes precedence. The change applies
during pack and cache regeneration, leaving the application's INI unchanged.
Repack existing bundles to pick it up. Retaining locals can increase memory use.

## Diagnostics

Execution follows `php -n` for error display. The packer asks OPcache to record compiler warnings so PHP reports them at module load time, including in dependencies. Fatal compile errors still reject the bundle. When tokenization or module compilation fails, phpc checks the original file with `php -n -l` without executing it. If PHP confirms a compile error, phpc reports the CLI diagnostic with the original absolute path and exits 255. It omits the lint command’s final summary. Other build failures retain the phpc diagnostic. Explicit writes to stderr stay on stderr. On Unix, `phpc run` and `phpc exec` report child signals and exit with 128 plus the signal number.

The [language parity suite](https://github.com/nWidart/phpc/blob/main/compatibility/README.md) compares stock PHP with both modes, including the exit status and each output stream.

## Runtime checks

- The manifest records a format version, the entry, PHP version, PHP binary and OPcache SHA-256 fingerprints, Zend system ID, and hashes of `native.so` and each module.
- The launcher compares runtime fingerprints, then copies only checksum-verified bytes into a fresh private directory. The extension checks Zend's system ID before executing the entry. Rebuild from source if the runtime changes or validation fails.
- The module loader uses OPcache's file cache with timestamp validation off and consistency checks on. The private cache is discarded after the command. Startup includes hashing, staging and a PHP runtime probe.
- Checksums detect accidental changes. Someone who can replace the bundle can replace its manifest. Treat a bundle as executable code and use trusted local inputs only. There is no signature, sandbox or portable bytecode guarantee.

The [stock CLI probe](https://github.com/nWidart/phpc/blob/main/experiments/vm-cache/README.md) shows why merely copying a cache file fails. The loader gives each open file its virtual name before OPcache compilation and uses that same key at execution. Integration tests move the output, remove inputs, compare against stock PHP with the root path substituted and reject missing files, damaged payloads and mismatched runtime metadata.
