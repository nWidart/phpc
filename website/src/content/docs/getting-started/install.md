---
title: Install phpc
description: Install the phpc SDK with Homebrew, the installer script or Composer, then check it with phpc doctor.
---

To build executables on your computer, install the phpc SDK and a C toolchain. The SDK contains the `phpc` command, PHP 8.4.29, its headers and the Rust HTTP server. You need no separately installed PHP or Rust. The SDK leaves your shell's PHP unchanged.

:::caution
phpc is experimental. Avoid production use.
:::

To try phpc without installing anything, [run the Docker trial](../../tutorials/first-compile/#try-it-with-docker).

## 1. Check your platform

The SDK supports these systems.

| System | CPU |
|---|---|
| macOS | Apple Silicon |
| Debian 12 | amd64 or arm64 |

On any other system, such as Windows or an Intel Mac, use Docker instead. [Try a script](../../tutorials/first-compile/#try-it-with-docker) or [build a web app](../../guides/docker/).

## 2. Install the C toolchain

phpc calls the system C compiler and linker for each build.

On macOS, install the Xcode Command Line Tools.

```sh
xcode-select --install
```

Finish the dialog before you continue. If the command reports that the tools are already installed, continue.

On Debian 12, run these two commands as root. They install the compiler, the development libraries and curl.

```sh
apt-get update
apt-get install -y --no-install-recommends build-essential libcurl4-openssl-dev \
  libxml2-dev libonig-dev libssl-dev libsqlite3-dev zlib1g-dev ca-certificates curl
```

## 3. Install the SDK

Choose one method. The current release is [v0.2.0](https://github.com/nWidart/phpc/releases/tag/v0.2.0).

### Homebrew

```sh
brew install nwidart/tap/phpc
```

Homebrew verifies the SDK archive and links only `phpc` into its `bin` directory. If Homebrew reports an untrusted tap, follow the [Homebrew notes](https://github.com/nWidart/phpc/blob/main/docs/packages.md#homebrew).

### Installer script

Run the installer as the user who will run phpc. First download it from the release. It needs curl.

```sh
curl -fsSLO https://github.com/nWidart/phpc/releases/download/v0.2.0/install-sdk.sh
```

Read the script, then run it and put `phpc` on your PATH.

```sh
sh install-sdk.sh
export PATH="$HOME/.local/bin:$PATH"
```

The installer checks the SDK's SHA-256 before it extracts the archive. It keeps the SDK under `~/.local/share/phpc` and links `phpc` into `~/.local/bin`. Add the `export` line to your shell profile, such as `~/.zshrc` or `~/.bashrc`, to keep `phpc` on your PATH in new terminals.

To install offline, to another prefix or from a CI run, see the [SDK installer options](https://github.com/nWidart/phpc/blob/main/docs/sdk.md#download-and-verify).

### Composer

Use this method to pin phpc for one Composer 2 project. Run these commands in the project root.

```sh
composer config repositories.phpc composer https://nwidart.github.io/phpc/composer
composer require --dev 'nwidart/phpc:^0.2.0'
vendor/bin/phpc --install-sdk
```

Composer installs a launcher at `vendor/bin/phpc`. The last command downloads the SDK into a cache that all your projects share. It needs curl. From the project root, type `vendor/bin/phpc` wherever these docs say `phpc`.

To install offline or move the cache, see the [Composer notes](https://github.com/nWidart/phpc/blob/main/docs/packages.md#composer-project).

## 4. Check the installation

Run the built-in check. With the Composer method, run `vendor/bin/phpc` from the project root instead.

```sh
phpc --version
phpc doctor
```

Expect the version you installed and three `OK` lines. The path on the PHP line depends on your install method.

```text
phpc 0.2.0
OK  PHP 8.4.29 NTS (/path/to/sdk/bin/php) with tokenizer
OK  phpc run
OK  phpc compile
```

`OK  phpc run` means phpc compiled a function and PHP loaded it. `OK  phpc compile` means phpc also built and ran a standalone executable.

`SKIP  phpc compile` means the `phpc` that ran has no SDK. For that line or any failure, [repair the installation](https://github.com/nWidart/phpc/blob/main/docs/installation.md).

## Upgrade or remove phpc

- **Homebrew.** Run `brew update`, then `brew upgrade nwidart/tap/phpc`. Remove with `brew uninstall nwidart/tap/phpc`.
- **Installer script.** Download `install-sdk.sh` from the new release, then run `sh install-sdk.sh --switch --tag vX.Y.Z` with that release's tag. Remove by deleting `~/.local/bin/phpc` and `~/.local/share/phpc`. See [upgrade and rollback](https://github.com/nWidart/phpc/blob/main/docs/sdk.md#deploy-and-upgrade).
- **Composer.** Run `composer require --dev 'nwidart/phpc:^X.Y.Z'` with the new version, then run `vendor/bin/phpc --install-sdk` again. Remove with `composer remove --dev nwidart/phpc`. The SDK cache stays in `~/.cache/phpc` unless you set `XDG_CACHE_HOME`.

After an upgrade, run `phpc doctor` and rebuild your executables.

## Next steps

- [Compile your first script](../../tutorials/first-compile/) and watch it run natively.
- [Serve your first page](../../tutorials/first-page/) from one executable.
- To change phpc itself, [build it from source](https://github.com/nWidart/phpc/blob/main/CONTRIBUTING.md#set-up).
