# Install phpc through a package manager

Both recipes pin the [experimental v0.1.0 SDK](https://github.com/nWidart/phpc/releases/tag/v0.1.0). They provide the released CLI and its private PHP without changing your shell's PHP. Newer commands on the main branch require a newer compiler. Leave `PHPC_EMBED_RUNTIME` and `PHPC_SERVER_LIB` unset.

Use Apple Silicon macOS or Debian 12 amd64 or arm64. You still need the [target C toolchain and system libraries](sdk.md#choose-a-target). To try phpc with Docker alone, see [Try a script](docker.md#try-a-script).

## Composer project

Use a trusted phpc checkout as a [path repository](https://getcomposer.org/doc/05-repositories.md#path) in a Composer 2 project. This works without publishing the launcher to Packagist. From the application root, adjust the relative path to that checkout.

```sh
composer config repositories.phpc path ../phpc/packages/composer
composer require --dev 'nwidart/phpc:@dev'
vendor/bin/phpc --install-sdk
vendor/bin/phpc doctor
```

Composer installs a [shell launcher](../packages/composer/bin/phpc) as a development dependency. It runs no package install scripts. Keep the checkout available at the same relative path on every development machine. Composer may symlink the checkout, so its changes can affect the launcher immediately. Pin the checkout revision for repeatable builds.

Only `--install-sdk` downloads the SDK. It requires curl, tar and either sha256sum or shasum. To install offline, supply the matching release archive instead.

```sh
vendor/bin/phpc --install-sdk /path/to/phpc-sdk-v0.1.0-aarch64-apple-darwin.tar.gz
```

The launcher checks the archive against the pinned SHA-256 before extraction. It reuses the installed SDK across projects under `$XDG_CACHE_HOME/phpc` or `$HOME/.cache/phpc`. Use a private, trusted cache with an absolute path without whitespace or colons. A cache hit skips both the download and extraction, even if an archive argument was supplied. To test a fresh install or recover from a damaged cache, export a new `XDG_CACHE_HOME` and rerun the install. Removing the Composer dependency leaves the cache intact.

Use `vendor/bin/phpc` in place of `phpc` in the [SDK examples](sdk.md#compile-a-script). All other commands pass their arguments and exit status through to the cached compiler.

## Homebrew

This repository doubles as a tap. Review the [formula](../Formula/phpc.rb) before trusting it. Check that `phpc` is free in your Homebrew prefix.

```sh
brew tap nwidart/phpc https://github.com/nWidart/phpc.git
brew install nwidart/phpc/phpc
phpc doctor
```

For a local test before publication, substitute `"file://$PWD"` for the URL from a committed phpc checkout. Homebrew verifies the matching release archive and keeps the SDK in the keg's `libexec` directory. Only `phpc` is linked into `bin`. Uninstall with `brew uninstall nwidart/phpc/phpc`. Remove the tap with `brew untap nwidart/phpc` if it is no longer needed.

## Check the recipes

From the checkout, run these checks with a matching release archive and an installed formula.

```sh
composer validate --strict packages/composer/composer.json
sh packages/test.sh /absolute/path/to/host-sdk.tar.gz
brew test nwidart/phpc/phpc
```

The Composer check creates a temporary application and cache, disables Packagist and checks offline installation, checksum rejection, cache reuse, native compilation, argument forwarding, exit status and conflicts. The formula test checks the compiler version and an embedded native build. For a release update, verify every SDK archive against its published checksum, then update both recipes and the version assertion together.
