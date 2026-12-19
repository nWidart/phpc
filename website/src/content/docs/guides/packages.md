---
title: Install phpc through a package manager
---

Both recipes pin the [experimental v0.2.0 SDK](https://github.com/nWidart/phpc/releases/tag/v0.2.0). They provide the released CLI and its private PHP without changing your shell's PHP. Newer commands on the main branch require a newer compiler. Leave `PHPC_EMBED_RUNTIME` and `PHPC_SERVER_LIB` unset.

Use Apple Silicon macOS or Debian 12 amd64 or arm64. For local compilation and `phpc doctor`, install the [target C toolchain and system libraries](../sdk/#choose-a-target). To [compile a single script for Linux with Docker](../docker-builds/#compile-a-linux-executable), skip `doctor` and the local toolchain.

## Composer project

Add the [Composer repository](https://nwidart.github.io/phpc/composer/packages.json) to a Composer 2 project. These commands also upgrade projects that required `^0.1.0`. Existing projects can stay on that version until ready to upgrade.

```sh
composer config repositories.phpc composer https://nwidart.github.io/phpc/composer
composer require --dev 'nwidart/phpc:^0.2.0'
vendor/bin/phpc --install-sdk
vendor/bin/phpc --version
```

With Docker running, build a single script from your project directory into a new output file.

```sh
vendor/bin/phpc compile --docker sum.php -o sum-linux
```

Composer installs a [shell launcher](https://github.com/nWidart/phpc/blob/main/packages/composer/bin/phpc) as a development dependency. It runs no package install scripts. Commit `composer.json` and `composer.lock` to share the same launcher. The lock records a GitHub URL pinned to a full commit and the launcher's checksum. The launcher stays out of `composer install --no-dev`.

Only `--install-sdk` downloads the SDK. It requires curl, tar and either sha256sum or shasum. To install offline, supply the matching release archive instead.

```sh
vendor/bin/phpc --install-sdk /path/to/phpc-sdk-v0.2.0-aarch64-apple-darwin.tar.gz
```

The launcher checks the archive against the pinned SHA-256 before extraction. It reuses the installed SDK across projects under `$XDG_CACHE_HOME/phpc` or `$HOME/.cache/phpc`. Use a private, trusted cache with an absolute path without whitespace or colons. A cache hit skips both the download and extraction, even if an archive argument was supplied. To test a fresh install or recover from a damaged cache, export a new `XDG_CACHE_HOME` and rerun the install. Removing the Composer dependency leaves the cache intact.

Use `vendor/bin/phpc` in place of `phpc` in the [SDK examples](../sdk/#compile-a-script). All other commands pass their arguments and exit status through to the cached compiler.

### Test a local checkout

To try launcher changes, use a [path repository](https://getcomposer.org/doc/05-repositories.md#path) instead. Adjust the relative path to a trusted checkout. Composer may symlink it, so keep the checkout available. Run the SDK installation and version checks above after requiring the package.

```sh
composer config repositories.phpc path ../phpc/packages/composer
composer require --dev 'nwidart/phpc:@dev'
```

## Homebrew

Install from [nWidart’s Homebrew tap](https://github.com/nWidart/homebrew-tap). Review the [formula](https://github.com/nWidart/homebrew-tap/blob/main/Formula/phpc.rb) before trusting it. Check that `phpc` is free in your Homebrew prefix.

```sh
brew install nwidart/tap/phpc
phpc --version
```

To upgrade, run `brew update` and `brew upgrade nwidart/tap/phpc`. Homebrew verifies the matching release archive and keeps the SDK in the keg’s `libexec` directory. Only `phpc` is linked into `bin`. Uninstall with `brew uninstall nwidart/tap/phpc`.

If you installed from the former `nwidart/phpc` tap, run `brew tap nwidart/tap` and `brew update`. The [migration entry](https://github.com/nWidart/phpc/blob/main/tap_migrations.json) points Homebrew to the new formula. If Homebrew reports an untrusted tap, review the formula and use `brew trust --formula nwidart/tap/phpc` to trust just that formula.

Check that `brew list --formula --full-name` shows `nwidart/tap/phpc` and that `phpc doctor` passes before removing the old tap with `brew untap nwidart/phpc`.

## Check the recipes

From the checkout, run these checks with a matching release archive and an installed formula.

```sh
composer validate --strict packages/composer/composer.json
(cd website && npm ci && npm run build)
sh packages/test-feed.sh
sh packages/test.sh /absolute/path/to/host-sdk.tar.gz
brew test nwidart/tap/phpc
```

The feed check verifies the previous version remains available, resolves the latest package, verifies the commit in the lock file and installs the launcher from a local mirror. The path repository check creates a temporary application and cache, disables Packagist and checks offline installation, checksum rejection, cache reuse, native compilation, argument forwarding, exit status and conflicts. The formula test checks the compiler version and an embedded native build. For a release update, verify every SDK archive against its published checksum, then update the formula in the tap, the Composer launcher, the [Composer feed](https://github.com/nWidart/phpc/blob/main/website/src/pages/composer/packages.json.ts) and version assertions together.
