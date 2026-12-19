---
title: Check your phpc installation
---

Run `phpc doctor` before compiling your application. It runs a private script in a temporary directory. Each `OK` for `phpc run` or `phpc compile` requires both the answer `18` and the trace `phpc_native_0 native`. PHP can produce the right answer in Zend even if it rejects a native extension.

- **`OK  phpc run`** means the selected PHP CLI, headers, compiler, linker and extension loader worked together.
- **`SKIP  phpc compile`** means no SDK or private embedded runtime was selected. This is normal for the compiler alone and the Docker trial. The command exits with status 0 after a successful run. To build executables, [install the SDK](../install/) and run its `bin/phpc doctor`.
- **`OK  phpc compile`** means doctor also built and ran a standalone CLI executable on this host.

A failed check exits with status 1. Read the original error on stderr and any hint below it. Fix the first failure and rerun doctor. An invalid runtime selection is a failure even if `phpc run` passed.

On Debian 12 amd64 or arm64 without a system compiler, try the [private compiler prototype](https://github.com/nWidart/phpc/blob/main/tools/managed-native/README.md). It downloads the SDK, compiler and headers into a directory you choose. Use that directory's `bin/phpc doctor` to test the private toolchain. Standalone executables still need [runtime libraries](../../guides/sdk/#deploy-and-upgrade).

## Choose a matching runtime

Use the complete SDK for Apple Silicon macOS or Debian 12 with glibc on amd64 or arm64. Build on the target OS and architecture. The SDK supplies PHP 8.4.29 NTS and its headers. If you see a wrong target, missing `embedded.version` or mismatched compiler, check which `phpc` you invoked. To rule out a stale override for one invocation, run the following with the path to your SDK.

```sh
sdk=/path/to/sdk
env -u PHPC_EMBED_RUNTIME "$sdk/bin/phpc" doctor
```

Only set `PHPC_EMBED_RUNTIME` for a [private embedded build](../../guides/executable/#build-the-toolchain-once). Point it at the installation root containing `embedded.version`, not its `bin` directory. Quote paths containing spaces. Project and temporary directories can contain spaces. The v3 SDK itself still requires a whitespace-free installation path.

Without the SDK, use PHP 8.3 or 8.4 NTS with tokenizer available under `php -n`. For missing PHP headers or a module API mismatch, check `php -n -v`, `php-config --version` and `php-config --includes`. Put both tools from the same installation first on PATH. Matching version strings alone do not prove the module can load.

## Reinstall a changed SDK

`invalid phpc SDK: checksum mismatch for <file>` means a file in the SDK no longer matches the release. phpc refuses to build executables with it. The message names `PHPC_EMBED_RUNTIME` even if you never set it, because the SDK's `phpc` selects its own directory.

Reinstall the SDK with the [method you used](../install/#3-install-the-sdk), then run `phpc doctor` again.

### Homebrew on macOS with phpc 0.2.0

On macOS, Homebrew rewrites `opcache.so` when it installs phpc 0.2.0. `phpc run` passes and `phpc compile` fails with the checksum error. `brew reinstall` repeats the change. Restore the file from the archive Homebrew downloaded.

```sh
tar -xzf "$(brew --cache nwidart/tap/phpc)" --strip-components=1 \
  -C "$(brew --prefix nwidart/tap/phpc)/libexec" \
  '*/lib/php/extensions/no-debug-non-zts-20240924/opcache.so'
phpc doctor
```

Expect three `OK` lines. If Homebrew has removed the download, run `brew fetch nwidart/tap/phpc` first. Alternatively, run `brew uninstall nwidart/tap/phpc` and use the [installer script](../install/#installer-script).

Releases after 0.2.0 ship an `opcache.so` that Homebrew leaves unchanged.

## Repair the host toolchain

On macOS, check `xcrun --find ld` and `xcrun --show-sdk-path`. If the linker, system headers or system libraries are missing, install or select the Xcode Command Line Tools with the macOS SDK.

On Debian 12, use the [build prerequisites](../../guides/sdk/#choose-a-target). For a missing `cc`, `ld` or C system header, check `build-essential` and `binutils`. A linker error such as `cannot find -lonig` can occur even when the runtime library is present.

| Missing link input or header | Debian 12 development package |
| --- | --- |
| `-lcurl` | `libcurl4-openssl-dev` |
| `-lxml2` | `libxml2-dev` |
| `-lonig` | `libonig-dev` |
| `-lssl`, `-lcrypto` | `libssl-dev` |
| `-lsqlite3` | `libsqlite3-dev` |
| `-lz`, `zlib.h` | `zlib1g-dev` |

If PHP or the executable fails to start and names a shared library, check the [runtime libraries](../../guides/sdk/#deploy-and-upgrade) and the loader's search path instead.

## Limits

Doctor recognizes common English compiler, linker and loader errors. Other tools and locales may only show the original diagnostic. A pass covers the CLI fixture on this machine. It does not verify a deployment host, cross-compilation, musl, Composer dependencies, optional extensions or a web server.

Doctor does not install software or change your shell. A future managed toolchain would need to supply a compatible compiler, linker, headers and platform libraries for each supported target. Today the host still supplies the C toolchain and system libraries.
