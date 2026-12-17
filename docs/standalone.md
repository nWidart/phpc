# Standalone macOS CLI

The experimental standalone command produces one executable for the build machine's architecture. It embeds PHP CLI, OPcache, their linked non-system libraries, the generated extension and the selected compiled Zend modules. The app starts the included PHP runtime as a child process. No PHP, Composer, Rust, Homebrew or phpc command is needed on the target.

## Build and run

Use a trusted PHP installation with matching php-config and opcache.so. The macOS build uses rustc (edition 2024), cc, otool, install_name_tool and codesign. Use a new output filename.

```sh
cargo build --release --locked
target/release/phpc standalone examples/demo.php target/my-demo
PHPC_TRACE=1 ./target/my-demo add
```

For Composer applications, `phpc standalone --composer path/to/entry output` discovers dependencies and packages a physical tree of PHP sources and assets. See [Composer mode](composer.md) for native method selection, credential exclusions and its extra project cache. The remaining instructions describe explicit compiled VM modules.

For multiple VM modules, list each dependency relative to the entry script's directory.

```sh
target/release/phpc standalone path/to/main.php target/my-cli lib/math.php
./target/my-cli --flag "two words"
```

Only listed modules are embedded. The [virtual paths and autoloading rules](bundles.md#paths-and-autoloading) apply, including the need for explicit paths such as `__DIR__ . '/lib/math.php'`. See the [Composer example](../examples/composer/README.md) for a class map. Only eligible functions in the entry script receive native kernels.

## What happens at launch

The build follows the Mach-O dependency graph and rewrites load commands on private copies. Apple system libraries remain external. Each staged binary is ad hoc signed. The compiler builds the VM cache with the relocated runtime and rustc embeds the binary files in the executable.

The application needs a writable temporary directory that permits execution. Under the user's temporary directory, it keeps two private caches named `phpc-runtime-<digest>` and `phpc-native-<digest>`. The first holds the runtime and libraries, the second the application's native extension. Each launch checks ownership, permissions, regular files, lengths and bytes against the embedded copies. A damaged or unexpected cache causes a fresh private extraction for that launch. The app leaves the suspect directory alone. Removing these caches while the application is stopped forces a fresh extraction. Use a private TMPDIR when testing isolated starts.

Every invocation stages the compiled application modules in a separate private directory and removes it on normal exit. Forced termination can leave that directory behind. The launcher passes through arguments, working directory, standard streams and exit codes. The PHP process checks the Zend system ID before entering the application. When MIBS is unset, the launcher sets it to an empty string so Net-SNMP skips the build machine's default MIB list. Supply your own SNMP data and configuration if needed.

## Verification and limits

- Verified locally on macOS arm64 with single-architecture PHP 8.4.29 and 8.3.38 NTS. The integration test moves the executable, deletes the source tree, clears PATH and denies reads from /opt/homebrew and /usr/local with sandbox-exec. It checks include resolution, native dispatch, overflow fallback, arguments, working directory, nonzero exit, cache damage and no overwrite. A separate local Composer run also denied access to the repository.
- This is local isolation evidence. A separate clean Mac, older OS versions, universal Mach-O binaries and public distribution have not been verified. The launcher and runtime have local signatures only. Distribution signing, notarization and third-party notices remain open.
- Optional dynamically loaded plugins, external data files, certificates, application assets and writable state are outside the dependency scan. Embedded bytecode can reveal literals. Use trusted inputs and keep secrets outside the executable.
- The [startup benchmark](../benchmarks/results.md#standalone-startup) separates extraction from repeated launches. The current general-purpose PHP distribution brings many libraries. A smaller runtime is a priority for reducing first-launch cost.
