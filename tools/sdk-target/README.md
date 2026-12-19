# Inspect an installed phpc SDK offline

Run [target.py](target.py) to see which libraries a build requests and which
libraries its executables actually reference. The tool builds two CLI programs
and runs them after moving them away from the build tree. It writes one JSON
document to stdout on success. A failed check exits nonzero with a short
diagnostic on stderr and no partial report.

Use a **trusted, already verified** [SDK v3](https://nwidart.github.io/phpc/guides/sdk/) on its native
target. The tool executes copied SDK programs, the host toolchain, Composer and
its own probes. Verify the archive and its origin before using it. The manifest
and file hashes identify the bytes tested. They cannot establish trust.

## Run

From the repository root, set `SDK` to the directory containing `sdk.json`.
Use Python 3.9 or newer, a working `cc` with headers and linker, and Composer 2
on PATH. Composer prepares only the Composer probe. The SDK supplies PHP,
php-config, PHP headers, OPcache, the producer object and the runtime archive.
Use a writable temporary directory outside the SDK without whitespace or colons.

```sh
python3 -B tools/sdk-target/target.py "$SDK"
python3 -B tools/sdk-target/target.py "$SDK" --artifact ./my-command
```

The optional `--artifact` flag can be repeated for trusted executables from
the same target. Only copies are inspected. Those executables never run.
The two probe builds still run with this option. Keep reports local. They
exclude paths and command output, but library names and hashes can identify
private builds.

| Native target | Additional build and inspection requirements | Verification here |
| --- | --- | --- |
| macOS Apple Silicon | Xcode Command Line Tools, macOS SDK and `otool` | Both probes on macOS 27.2.1 arm64 with networking denied |
| Debian 12 amd64 and arm64 | [SDK development packages](https://nwidart.github.io/phpc/guides/sdk/#choose-a-target) and GNU `readelf` from binutils | Both probes on Debian 12 arm64 with a separate runtime container, plus synthetic ELF checks |

No downloads, system installs or changes to the caller's toolchain are needed
during inspection. The tool copies the SDK to a private directory, checks
target and critical file digests, and relies on the packaged compiler's v3
verification during each build. It ignores ambient runtime overrides. Composer
uses a fresh home, a local path package, disabled Packagist and networking,
and no plugins or scripts. This assumes trusted tools and PATH. The tool
does not enforce an OS network sandbox.

## Check on a fresh host

The [SDK workflow](../../.github/workflows/web-sdk.yml) transfers the report
and two probe binaries to a fresh runner for the same target. To reproduce
the check, build a **new directory** on the SDK host.

```sh
python3 -B tools/sdk-target/relocate.py probes --build-from "$SDK"
```

Copy `probes/`, `target.py` and `relocate.py` to a trusted machine with
Python 3.9+ and the [runtime libraries](https://nwidart.github.io/phpc/guides/sdk/#deploy-and-upgrade).
Use an ordinary user account. Run from the directory containing those files.

```sh
python3 -B relocate.py probes
```

Only accept bundles from trusted builds. A replaced report can describe
malicious executables. The verifier checks the target and both hashes before
executing either private copy with an empty PATH. It compares the PHP identity,
application results and loaded extensions against the build host's observations.
The Debian runner has no PHP, SDK or compiler. The macOS runner can have
preinstalled tools. Neither needs a binary inspection tool for this step.

## Read the [version 1 schema](schema.json)

- `sdk` identifies the target for all records. It includes the SHA-256 of
  `sdk.json`, the phpc version and binary digest, PHP ABI, ordered registry
  and digests for the build PHP, runtime (`libphpc.a`) and OPcache.
- `build.sdk_dependencies` describes the compiler, PHP and OPcache on the
  build machine. A temporary [cc wrapper](record-cc) forwards arguments to
  the original driver and records the union of explicit `-l` requests in
  `build.link_libraries`. This omits implicit driver inputs and does not
  translate link names into package names. A successful build exercises the
  linker and headers selected by that driver.
- `deployment.simple` uses the full registry and checks integer addition.
  `deployment.composer` uses `--auto-extensions --composer`, autoloads a
  local dependency and checks an in-memory SQLite query. The tool moves both
  binaries, deletes the SDK copy, sources, vendor tree and build directory,
  then runs each with only an empty PATH in its environment. Both must return
  42 and report the expected PHP version and build flags. Each record binds
  the executable SHA-256 to its observed loaded extensions, including Core,
  phpc and Zend OPcache. These lists can differ from the SDK registry.
- `unbound_artifacts` follows argument order. Match by SHA-256. A library
  listing alone cannot prove which SDK built a binary or which extensions it
  loads. Both fields stay unknown.
- `null` means unknown or inapplicable. Direct dependencies come from Mach-O
  load commands (including weak links) or ELF `DT_NEEDED`. The loader is
  separate. Only basenames survive, so different install paths can collapse
  to one name. `macos_minimum` records `LC_BUILD_VERSION` when present.
  Search paths, symbol version requirements, transitive libraries and dynamic
  loads remain unverified. Review CA roots, OpenSSL providers, credentials,
  services and writable state separately for your app.

An empty PATH checks independence from a PHP command on this host. It cannot
establish that another machine has compatible libraries or data. No clean-host,
web, cross-target, universal Mach-O, static ELF or musl coverage is claimed.
A missing tool, wrong architecture, damaged input, link failure or failed
relocation stops the report. For local diagnostics use the matching
`phpc doctor` where available and check the SDK prerequisites above.

## Test

```sh
python3 -B tools/sdk-target/test_target.py
PHPC_TEST_SDK="$SDK" python3 -B tools/sdk-target/test_target.py
```

The first command runs standard-library regression tests and skips the real
SDK case. The second runs it too. To check a captured document independently,
use an existing offline JSON Schema Draft 2020-12 validator with [schema.json](schema.json).
