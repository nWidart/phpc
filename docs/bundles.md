# Experimental compiled bundles

For automatic dependency discovery, filesystem reads and Blade views, see [Composer builds](composer.md). Those builds use physical files and readable PHP. This page covers the separate compiled VM format.

A bundle holds native kernels and Zend opcodes for a specific local PHP build. Use the same CLI toolchain that built it. The current loader targets a Unix PHP CLI with OPcache available through `-n -d zend_extension=opcache` and an `opcache.so` file in the extension directory.

~~~sh
phpc pack path/to/main.php app.vm lib/math.php lib/messages.php
phpc exec app.vm --flag "two words"
~~~

The output directory must be new. List every supporting module relative to the entry's directory. The entry must end in `.php`. Explicit dependencies may end in `.php` or `.inc`. The packer accepts ASCII letters, digits, dot, underscore, hyphen and slash in relative filenames. It rejects parent traversal, duplicate modules and embedded compiler payloads. It compiles each file in a fresh CLI process without executing application statements. Only the entry gets native kernels. Dependencies run as Zend bytecode.

## Paths and autoloading

The entry above sees `/__phpc__/main.php` as its filename and first argument. Use `require __DIR__ . '/lib/math.php';` for a bundled module. The loader normalizes dot segments under `/__phpc__/` and preserves include-once identity. A private launcher file satisfies the CLI's initial open. Zend compiles the virtual entry as the primary script so there is no extra require frame in backtraces.

These virtual paths support loading PHP code. They do not form a general filesystem. Ordinary file reads, stat checks, bare relative includes, resources and writable paths still depend on the host. Use an authoritative Composer class map to avoid filesystem discovery. No dependency scanner, assets or writable state are bundled. Never package secrets. Bytecode can contain string literals.

INI parsing uses PHP's normal file loader. A virtual path has no readable source behind it. Keep INI files and other data on disk and pass a physical path. Repack existing bundles and rebuild standalone binaries to pick up changes to the embedded loader.

## Diagnostics

Execution follows `php -n` for error display. The packer asks OPcache to record compiler warnings so PHP reports them at module load time, including in dependencies. Fatal compile errors still reject the bundle. When tokenization or module compilation fails, phpc checks the original file with `php -n -l` without executing it. If PHP confirms a compile error, phpc reports the CLI diagnostic with the original absolute path and exits 255. It omits the lint command’s final summary. Other build failures retain the phpc diagnostic. Explicit writes to stderr stay on stderr. On Unix, `phpc run` and `phpc exec` report child signals and exit with 128 plus the signal number.

The [language parity suite](../compatibility/README.md) compares stock PHP with both modes, including the exit status and each output stream.

## Runtime checks

- The manifest records a format version, the entry, PHP version, PHP binary and OPcache SHA-256 fingerprints, Zend system ID, and hashes of `native.so` and each module.
- The launcher compares runtime fingerprints, then copies only checksum-verified bytes into a fresh private directory. The extension checks Zend's system ID before executing the entry. Rebuild from source if the runtime changes or validation fails.
- The module loader uses OPcache's file cache with timestamp validation off and consistency checks on. The private cache is discarded after the command. Startup includes hashing, staging and a PHP runtime probe.
- Checksums detect accidental changes. Someone who can replace the bundle can replace its manifest. Treat a bundle as executable code and use trusted local inputs only. There is no signature, sandbox or portable bytecode guarantee.

The [stock CLI probe](../experiments/vm-cache/README.md) shows why merely copying a cache file fails. The loader gives each open file its virtual name before OPcache compilation and uses that same key at execution. Integration tests move the output, remove inputs, compare against stock PHP with the root path substituted and reject missing files, damaged payloads and mismatched runtime metadata.
