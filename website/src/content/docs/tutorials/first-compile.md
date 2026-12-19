---
title: Compile your first script
---

Run a small loop and check that phpc executes it natively. Choose Docker to try it without installing PHP, Rust or a C compiler. You can also save an executable for Linux with Docker or for your computer with the phpc SDK.

:::caution
phpc is experimental. Use a new directory without private files.
:::

## Save the script

Save this as `sum.php` in your test directory.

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

## Try it with Docker

Run this command from your test directory. Docker downloads the [trial image](https://hub.docker.com/r/nwidart/phpc-trial) for Linux amd64 or arm64 on the first run. The script runs with a read-only mount and no network access.

```sh
docker run --rm --network none -v "$PWD:/app:ro" -e PHPC_TRACE=1 nwidart/phpc-trial:v0.2.0 run sum.php 4
```

Expect `18` on stdout. The line `phpc_native_0 native` on stderr confirms that the loop ran natively. Try [overflow fallback](../fallback/) with the same image.

If the [release](https://github.com/nWidart/phpc/releases) is unavailable, [build the image from source](https://github.com/nWidart/phpc/blob/main/docs/docker.md#try-a-script) and substitute `phpc-trial:local` for `nwidart/phpc-trial:v0.2.0`.

## Save a Linux executable with Docker

With Docker running, install [phpc 0.2.0](https://github.com/nWidart/phpc/releases/tag/v0.2.0) for your host. The smaller compiler archive is enough. You can also use `brew install nwidart/tap/phpc` or [install through Composer](https://github.com/nWidart/phpc/blob/main/docs/packages.md#composer-project) and substitute `vendor/bin/phpc` below. This [Docker build](https://github.com/nWidart/phpc/blob/main/docs/docker.md#compile-a-linux-executable) needs no local C compiler, PHP headers or extension setup.

```sh
phpc compile --docker sum.php -o sum-linux
```

Even on a Mac, this produces a **Linux** executable for your CPU architecture. Copy it to a [compatible Linux system](https://github.com/nWidart/phpc/blob/main/docs/sdk.md#deploy-and-upgrade) and run `PHPC_TRACE=1 ./sum-linux 4`. Expect the same `18` and native trace. Use a trusted Docker context because the active daemon receives the script.

## Reuse the build

To create an executable for your computer, [install the phpc SDK](https://github.com/nWidart/phpc/blob/main/docs/sdk.md) on Apple Silicon or Linux amd64/arm64. It supplies PHP and its headers. You need the platform's C toolchain. The Docker trial above can be used independently.

From the directory containing `sum.php`, choose a fresh name for the executable.

```sh
phpc compile sum.php -o sum
PHPC_TRACE=1 ./sum 4
```

Expect the same result and trace. Run `./sum 4` again without compiling or loading any extension by hand. Rebuild after changing the source. The executable includes PHP and needs [compatible system libraries](https://github.com/nWidart/phpc/blob/main/docs/sdk.md#deploy-and-upgrade).

Use `phpc inspect sum.php` to see the function `total` and operation `checked_loop`. Use `PHPC_TRACE=1 phpc run sum.php 4` to compile and run in one step without saving an executable.
