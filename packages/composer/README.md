# phpc Composer launcher

Install the [phpc](https://github.com/nWidart/phpc) SDK launcher as a development dependency.

```sh
composer require --dev nwidart/phpc
vendor/bin/phpc --install-sdk
vendor/bin/phpc --version
```

Composer installs only the launcher. The explicit install command downloads and verifies the SDK. See the [installation guide](https://github.com/nWidart/phpc/blob/main/docs/packages.md) for supported platforms, prerequisites and offline installation.

This repository mirrors [packages/composer](https://github.com/nWidart/phpc/tree/main/packages/composer). Please report issues in [nWidart/phpc](https://github.com/nWidart/phpc/issues).
