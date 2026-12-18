---
title: Compile your first script
---

You’ll run a small loop in PHP, then check that phpc runs the same loop natively.

:::caution
Use a test directory. phpc is experimental. Tests cover macOS arm64 with PHP 8.3 and 8.4, Debian 12 arm64 with PHP 8.4 and Linux x86-64 in the official PHP 8.4 Docker image. Windows is unsupported.
:::

## Check your tools

Use PHP 8.3 or 8.4 CLI **NTS** with matching headers, a C compiler and zlib headers. Run these checks in a shell.

```sh
php -n -v
php-config --version
php -n -m | grep tokenizer
cc --version
```

Check for `NTS`, matching PHP versions and a line reading `tokenizer`. If that line is missing, use a PHP build with tokenizer built in. Homebrew PHP and the official `php:8.4-cli` image work. PHP 8.5 remains unsupported even if tokenizer is built in, as on Arch Linux. The default Debian and Ubuntu packages load tokenizer through an INI file that `-n` skips.

## Install phpc

If rustup has no default toolchain, run `rustup default stable` first. With stable Rust and Cargo installed, run

```sh
cargo install phpc --locked
```

You can also use a [release binary](https://github.com/nWidart/phpc/releases) on macOS arm64 or Linux with glibc 2.35 or newer. The release binaries themselves remain untested.

## Run the loop

Save this as `sum.php`:

```php
<?php
declare(strict_types=1);

function total(int $n): int {
    $sum = 0;
    for ($i = 0; $i < $n; ++$i) {
        $sum += 3 * ($i & 255);
    }
    return $sum;
}

echo total((int) ($argv[1] ?? 1000000)), "\n";
```

First run the script with plain PHP.

```sh
php -n sum.php 4
```

You should see `18`. Now look for `total` and `checked_loop` in the inspection output.

```sh
phpc inspect sum.php
```

Run it with tracing enabled.

```sh
PHPC_TRACE=1 phpc run sum.php 4
```

You should see `18` again. The line `phpc_native_0 native` on stderr confirms that the loop ran natively.

## Reuse the build

`run` recompiles every time. Choose a directory name that doesn’t exist yet.

```sh
phpc build sum.php dist
php -n -d "extension=$PWD/dist/native.so" dist/main.php 4
```

The result is still `18`. Keep the same PHP minor version, NTS build, OS and CPU architecture when loading the extension.

Next, [trigger a fallback](../fallback/) to see what happens when an integer overflows.
