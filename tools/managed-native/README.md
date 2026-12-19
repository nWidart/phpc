# Try a private Debian compiler

This experimental installer compiles a PHP script on Debian 12 arm64 or amd64
without root, Docker, PHP, Rust, a system C compiler or development headers.
Use a trusted checkout on a standard Debian 12 system with Bash, coreutils,
dpkg, tar, gzip, curl and CA certificates. Use the same architecture for build
and deployment.

## Install and try it

From the repository root, choose a **new directory** in an existing private
parent. Use only ASCII letters, digits, dots, underscores, slashes and hyphens
in its full path. The SDK and dynamic loader impose path restrictions.

```sh
prefix="$HOME/phpc-native"
bash tools/managed-native/install.sh "$prefix"
"$prefix/bin/phpc" doctor
"$prefix/bin/phpc" compile examples/demo.php -o demo
```

Choose a fresh output name. The installer checks a real native call and a
standalone executable before making the directory visible. Look for both
`OK  phpc run` and `OK  phpc compile`. To try the executable on the build
host using the private libraries, run

```sh
LD_LIBRARY_PATH="$prefix/sysroot/usr/lib/$(uname -m)-linux-gnu" PHPC_TRACE=1 ./demo
```

Expect two answers of 42, then an overflow error handled by Zend. The trace
contains both `native` and `fallback`. To deploy, copy just the executable
to a compatible host with the [runtime libraries](https://nwidart.github.io/phpc/guides/sdk/#deploy-and-upgrade).
On that host run `PHPC_TRACE=1 ./demo` without any build environment variables.
The executable still uses the host loader and shared libraries.

## Offline use and rollback

Subsequent builds need no network access. To reinstall on a matching machine,
copy the entire `downloads` directory and this tool from the same trusted
revision. For example, on the original host, run

```sh
bash tools/managed-native/install.sh --from "$prefix/downloads" "$HOME/phpc-candidate"
"$HOME/phpc-candidate/bin/phpc" doctor
```

The installer stages files in the destination parent, rechecks every archive
and publishes with a single no-clobber rename. Existing directories, files and
symlinks are refused. To upgrade, use a separate directory, test the candidate
and point your build command at its wrapper. To roll back, invoke the old
wrapper again. No global command or system package is changed. A hard kill can
leave a private `.phpc-native.*` staging directory beside the destination.

## Inputs and limits

- The [arm64](bookworm-arm64.lock) and [amd64](bookworm-amd64.lock) locks
  pin the published [v0.2.0 SDK](https://github.com/nWidart/phpc/releases/tag/v0.2.0)
  and 18 Debian archives by SHA-256. The SDK is the released compiler even
  when this checkout contains newer code. The Debian files are extracted
  privately without running package scripts. No packages are redistributed here.
- The wrapper selects private GCC 12, assembler, linker and headers for that
  process. It also exposes private libraries to the SDK and its children.
  Debian supplies glibc, the loader and the shared libraries installed with
  curl, including libcurl, OpenSSL and zlib. This is not a hermetic sysroot.
  Run trusted code only. Protect the installed tree like any compiler.
- Checksums bind the inputs to this checkout. They cannot authenticate the
  checkout or guarantee that pinned packages remain secure. Review security
  updates before use. If a mirror retires a version, use a verified offline
  copy or refresh the lock. Never skip the hash check.
- To refresh a Debian lock, use a clean matching Debian 12 host, refresh the
  signed bookworm, updates and security indexes, and run
  `apt-get --print-uris download` with the package names in the lock from an
  empty directory. Review each URI and SHA-256, convert HTTP to HTTPS and
  verify the downloaded bytes. Cross-check SDK hashes against the GitHub
  release metadata. Rerun both native jobs before adopting a new lock.
- This probe covers a single CLI script. It does not establish support for
  cross-compilation, musl, macOS, web applications or other PHP versions.

## Reproduce the clean-host checks

Docker provides separate test machines only. From the repository root run

```sh
docker build --no-cache --progress=plain -f tools/managed-native/test.Dockerfile .
```

The [workflow](../../.github/workflows/managed-native.yml) uses separate
native arm64 and amd64 runners. The [build stage](test.Dockerfile) runs as
UID 10001, with curl and CA certificates added to the Debian base. It checks
for absent compiler tools and PHP. The [offline tests](test.sh) exercise cache
corruption, interrupted extraction, file conflicts, reinstall, native execution
and returning to the original installation. A second stage receives only the
executable and checks the output and traces with an empty PATH and no network.
